"""Run, check, write or review a paired event study. Local unless explicitly authorized."""
import argparse
import hashlib
import json
from pathlib import Path
import sys

import _event_analysis as analysis
import _event_paper as paper
import _scholar_model as model
from _publication_files import digest_file, ensure_unlinked
from autoresearch import digest, write_atomic
from event_prepare import check_plan, locked, prepare
import research


def sha(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def read(path):
    ensure_unlinked(path)
    return json.loads(path.read_text(encoding="utf-8"))


def save(path, value):
    ensure_unlinked(path)
    write_atomic(path, (json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + "\n").encode(), new=True)


def source_check(data, plan_path):
    ensure_unlinked(plan_path)
    if json.loads(plan_path.read_text(encoding="utf-8-sig")) != data["plan"]:
        raise ValueError("Input plan has changed")
    for src, raw in zip(data["plan"]["sources"], data["sources"], strict=True):
        for name, file in zip(src["files"], raw["files"], strict=True):
            path = plan_path.parent / name
            ensure_unlinked(path)
            if digest_file(path) != file["sha256"]:
                raise ValueError("A source file has changed")


def compute(folder, data, create, replay):
    plan = data["plan"]
    check_plan(plan)
    if data["version"] != 1 or data["reducer"] != digest_file(Path(__file__).with_name("event_prepare.py")):
        raise ValueError("Event preparation version mismatch")
    path = folder / "analysis.json"
    ensure_unlinked(path)
    if create and path.exists():
        raise ValueError("Analysis already exists. Verify it or start a different project.")
    saved = None if create else read(path)
    fingerprint = digest(data)
    if saved and saved["counts"] != fingerprint:
        raise ValueError("Grouped data or plan changed")
    results = []
    for i, (src, raw) in enumerate(zip(plan["sources"], data["sources"], strict=True)):
        if len(src["files"]) != len(raw["files"]):
            raise ValueError("File count mismatch")
        row = analysis.analyze(raw, plan["thresholds"], len(plan["sources"]))
        for field in ("rows", "missing", "missing_purchases"):
            row[field] = sum(f[field] for f in raw["files"])
        row["redraw"] = analysis.redraw(raw) if create or replay else saved["results"][i]["redraw"]
        results.append(row)
    record = dict(results=results, counts=fingerprint, engine=digest_file(Path(analysis.__file__)))
    record["sha256"] = digest(record)
    if create:
        save(path, record)
    elif saved != record:
        raise ValueError("Recomputed event results do not match the saved analysis")
    return results


def stage(project, data, results, command, consent):
    folder = project / "events"
    text = review = None
    next_stage = token = None
    for role, schema, name in (("author", paper.AUTHOR, "paper.md"), ("review", paper.REVIEW, "review.md")):
        request, answer, output = (folder / n for n in (role + ".request.json", role + ".json", name))
        for path in (request, answer, output):
            ensure_unlinked(path)
        prompt = paper.prompt(data, results, text)
        expected = sha(prompt)
        if command == role:
            if expected != consent:
                raise ValueError("Verify the current content before authorizing this request")
            if any(p.exists() for p in (request, answer, output)):
                raise ValueError("This request was already recorded. No automatic retry.")
            save(request, {"sha256": expected})
            response = model.request(prompt, schema, project, batched=True)
            save(answer, {"response": response, "sha256": digest(response)})
        elif not request.exists():
            if output.exists() or answer.exists() or command == "review":
                raise ValueError("Missing a prerequisite or a request record")
            if role == "author" and any((folder / n).exists() for n in ("review.request.json", "review.json", "review.md")):
                raise ValueError("Orphan review")
            next_stage, token = role, expected
            break
        if read(request) != {"sha256": expected}:
            raise ValueError("The submitted content no longer matches this project")
        if not answer.exists():
            raise ValueError("Attempt recorded without a response. No automatic retry.")
        record = read(answer)
        response = record["response"]
        if digest(response) != record["sha256"]:
            raise ValueError("Changed model response")
        if role == "author":
            text = response
            rendered = paper.article(data, results, text)
        else:
            review = response
            rendered = paper.critique(response)
        if command == role:
            write_atomic(output, rendered.encode(), new=True)
        elif output.read_bytes() != rendered.encode():
            raise ValueError("Saved manuscript or review has changed")
    return dict(article=paper.article(data, results, text), authored=text is not None, review=review,
                next_stage=next_stage, token=token)


def execute(project, command, *, plan=None, consent=None, replay=False):
    with locked(project):
        if command == "prepare":
            return prepare(project, plan)
        folder = project / "events"
        data = read(folder / "counts.json")
        if research.read_project(project / "research.json")["question"] != data["question"]:
            raise ValueError("Event data belong to a different question")
        if plan:
            source_check(data, plan)
        results = compute(folder, data, command == "run", replay)
        state = stage(project, data, results, command, consent)
        state["sources"] = [dict(label=s["label"], **{k: row[k] for k in
                            ("rows", "users", "c", "changed", "cap", "leading")})
                            for s, row in zip(data["plan"]["sources"], results, strict=True)]
        return state


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("prepare", "run", "verify", "author", "review"))
    parser.add_argument("project", type=Path)
    parser.add_argument("--plan", type=Path)
    parser.add_argument("--replay", action="store_true", help="Repeat the within-user key draws during verification")
    parser.add_argument("--allow-codex", metavar="PROMPT_SHA256", help="Authorize one call for the checked input")
    args = parser.parse_args()
    if ((args.command in ("author", "review")) != bool(args.allow_codex)
            or (args.command == "prepare" and not args.plan)
            or (args.plan and args.command not in ("prepare", "verify"))
            or (args.replay and args.command != "verify")):
        parser.error("Use --plan for preparation, --allow-codex only for one account stage, --replay only to verify")
    try:
        result = execute(args.project, args.command, plan=args.plan, consent=args.allow_codex, replay=args.replay)
        print(json.dumps(result, allow_nan=False))
    except (ValueError, KeyError, IndexError, OSError, TypeError, OverflowError) as exc:
        print(json.dumps({"error": str(exc)}), file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
