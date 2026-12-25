"""Analyze a fixed binary rule across groups in a completed public CSV study."""

import argparse
import importlib.util
import json
from pathlib import Path
import sys
from types import SimpleNamespace

import _classification as stats
import _classification_paper as paper
import _scholar_model as model
import _scholar_public as public
import _scholar_reading as reading
import _scholar_sources as sources
import scholar as sc

STATE = "study.json"


def retained(project):
    for name in ("research.json", sc.STATE, "scholar"):
        sc.ensure_unlinked(project / name)
    question = sc.research.read_project(project / "research.json")["question"]
    args = SimpleNamespace(command="verify", python_experiment=None, ddp_config=None, training_budget=None)
    source, pending = sc.load(project, question, args)
    if (pending or source["status"] != "completed" or source["schema_version"] != 3
            or not source["allow_data"] or (source["dataset"] or {}).get("storage") != "csv"):
        raise ValueError("A completed, verified public CSV study is required.")
    return source


def citation(work):
    return {key: work[key] for key in ("title", "authors", "year", "url", "provider", "retrieved_at")}


def excerpts(source):
    notes = {s["source_id"]: s for s in sc.read_notes(source) if s["quote"]}
    works = {s["id"]: s for s in source["sources"]}
    result = {}
    for item in sc.latest(source, "design")["evidence"]:
        sid = item["source_id"]
        if sid in notes and item["field"] == "full_text" and notes[sid]["quote"] == item["quote"]:
            result[sid] = dict(citation(works[sid]), excerpt=item["quote"], summary=notes[sid]["summary"],
                               scope="verified excerpt and reading note")
        elif item["field"] == "title":
            result[sid] = dict(citation(works[sid]), scope="title only")
    return result


def search(plan, previous):
    """Keep up to four distinct hits per query and index. Prefer records with abstracts."""
    log, found = [], {}
    seen = {r["url"] for r in previous.values()}
    for provider in ("Crossref", "OpenAlex"):
        for q in public.terms(plan["queries"]):
            rows = reading._search_one((provider, q, 8))
            rec = dict(provider=provider, query=q, hits=[], retrieved_at=public.now())
            log.append(rec)
            if not isinstance(rows, list):
                rec["status"] = "rate_limited" if rows == "limited" else "unavailable"
                break
            rec.update(status="ok", returned=len(rows))
            works = [sources._normalise(provider, row, rec["retrieved_at"]) for row in rows]
            for w in sorted(filter(None, works), key=lambda w: not w["abstract"]):
                if w["url"] in seen:
                    continue
                seen.add(w["url"])
                sid = f"N{len(found)+1}"
                found[sid] = dict(citation(w), abstract=w["abstract"],
                                  scope="indexed abstract" if w["abstract"] else "title only")
                rec["hits"].append(sid)
                if len(rec["hits"]) == 4:
                    break
    if not found:
        raise ValueError("No new scholarly records. Check the public queries and index availability.")
    return log, found


def initial(source, plan, freq, log, found, limit):
    fields = ("title", "url", "license", "authors", "description", "download_sha256")
    return dict(source_sha256=sc.digest(source), data={k: source["dataset"][k] for k in fields},
                plan=plan, exploration=stats.explore(plan, freq), search=log, sources={**excerpts(source), **found},
                max_requests=limit, calls=[], answers={}, followups={})


def apply(state, stage, answer, freq):
    plan = state["plan"]
    state["answers"][stage] = answer
    if stage == "hypothesis":
        state["analysis"] = stats.analysis(plan, freq)
    if stage in ("hypothesis", "review"):
        name = answer["experiment"]
        state["followups"][name] = stats.followup(plan, freq, name)


def save(out, state, new=False):
    text = sc.research.serialize(dict(state, state_sha256=sc.digest(state)))
    sc.write_atomic(out / STATE, text.encode(), new=new)


def load(out):
    saved = json.loads((out / STATE).read_text(encoding="utf-8"))
    if saved.pop("state_sha256") != sc.digest(saved) or not 6 <= saved["max_requests"] <= 10:
        raise ValueError("The classification record or budget changed.")
    return saved


def compare(state, spec, project, source, freq):
    other = None
    if spec["other"] is not None:
        plan = state["plan"]
        sub = plan["stratum"]
        if not sub or spec["other"] == sub["value"]:
            raise ValueError("Use a distinct second level for standardization.")
        level = dict(sub, value=spec["other"])
        other = stats.observations(project, source["dataset"], dict(plan, stratum=level))
    state["comparison"] = spec
    state["contrasts"] = stats.compare(state["plan"], freq, spec["groups"], other)


def recompute(source, saved, freq, project):
    found = {k: v for k, v in saved["sources"].items() if k.startswith("N")}
    state = initial(source, saved["plan"], freq, saved["search"], found, saved["max_requests"])
    if "comparison" in saved:
        compare(state, saved["comparison"], project, source, freq)
    next_stage = 0
    for call in saved["calls"]:
        if next_stage >= len(paper.STAGES) or call["stage"] != paper.STAGES[next_stage]:
            raise ValueError("Invalid request sequence.")
        stage = call["stage"]
        if call["accepted"]:
            paper.validate(stage, saved["answers"][stage], state)
            apply(state, stage, saved["answers"][stage], freq)
            next_stage += 1
        state["calls"].append(call)
    if len(state["calls"]) > state["max_requests"] or sc.digest(state) != sc.digest(saved):
        raise ValueError("The study does not match the retained inputs or recalculated results.")
    return state


def advance(out, state, freq):
    while len(state["answers"]) < len(paper.STAGES):
        stage = paper.STAGES[len(state["answers"])]
        if len(state["calls"]) >= state["max_requests"]:
            raise ValueError("Codex request budget exhausted.")
        schema, task = paper.task(stage, state)
        prompt = paper.RULES + "\n" + task
        if state["calls"] and "format_error" in state["calls"][-1]:
            prompt += "\nCorrect the previous format error. " + state["calls"][-1]["format_error"]
        prompt += "\nDATA\n" + json.dumps(paper.context(stage, state), ensure_ascii=False, allow_nan=False)
        call = dict(stage=stage, at=public.now(), accepted=False)
        state["calls"].append(call)
        save(out, state)
        answer = model.request(prompt, schema, out, batched=True)
        try:
            paper.validate(stage, answer, state)
        except ValueError as exc:
            call["format_error"] = str(exc)
            save(out, state)
            if stage in ("draft", "revise") and sum(x["stage"] == stage for x in state["calls"]) < 2:
                continue
            raise
        apply(state, stage, answer, freq)
        call["accepted"] = True
        save(out, state)


def documents(out, state, verify):
    files = {"paper.md": paper.manuscript(state, "revise"), "review.md": paper.report(state)}
    if state.get("comparison", {}).get("post_review"):
        files["supplement.md"] = paper.supplement(state)
    for name, text in files.items():
        path = out / name
        if verify or path.exists():
            if path.read_bytes() != text.encode():
                raise ValueError(f"{name} differs from the reviewed record.")
        else:
            sc.write_atomic(path, text.encode(), new=True)


def execute(args):
    project, out = args.project.absolute(), args.output.absolute()
    sc.ensure_unlinked(project / "research.json")
    for name in (STATE, "paper.md", "review.md", "supplement.md"):
        sc.ensure_unlinked(out / name)
    if out.resolve().is_relative_to(project.resolve()):
        raise ValueError("Keep the new output separate from the source study.")
    if importlib.util.find_spec("scipy") is None:
        raise ValueError("Classification requires SciPy in this Python environment.")
    if args.command in ("start", "supplement"):
        if args.other_level and not args.compare:
            raise ValueError("Use --other-level together with --compare.")
        spec = dict(groups=args.compare, other=args.other_level, post_review=args.command == "supplement")
    with (project / "research.json").open("rb") as guard:
        sc.lock_project(guard)
        source = retained(project)
        if args.command == "start":
            if not args.allow_search or out.exists():
                raise ValueError("Specify --allow-search and a new output folder.")
            plan = json.load(sys.stdin) if args.plan == "-" else json.loads(Path(args.plan).read_text("utf-8-sig"))
            freq = stats.observations(project, source["dataset"], plan)
            state = initial(source, plan, freq, [], {}, args.max_requests)
            if args.compare:
                compare(state, spec, project, source, freq)
            state["search"], found = search(plan, state["sources"])
            state["sources"].update(found)
            out.mkdir()
            save(out, state, new=True)
        else:
            saved = load(out)
            freq = stats.observations(project, source["dataset"], saved["plan"])
            state = recompute(source, saved, freq, project)
            if args.command == "run":
                if not args.allow_codex:
                    raise ValueError("Specify --allow-codex to authorize a fresh call or resume.")
                advance(out, state, freq)
            if "verdict" not in state["answers"]:
                raise ValueError("This review is incomplete.")
            if args.command == "supplement":
                documents(out, state, True)
                if "comparison" in state or (out / "supplement.md").exists():
                    raise ValueError("A comparison has already been recorded.")
                compare(state, spec, project, source, freq)
                save(out, state)
            documents(out, state, args.command == "verify")
    return dict(verified=args.command == "verify", calls=len(state["calls"]), rows=sum(freq.values()),
                searches=state["search"], records=len(state["sources"]),
                decision=state["answers"].get("verdict", {}).get("decision"))


def main(argv):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("start", "run", "supplement", "verify"):
        cmd = commands.add_parser(name, allow_abbrev=False)
        cmd.add_argument("project", type=Path)
        cmd.add_argument("output", type=Path)
        if name in ("start", "supplement"):
            cmd.add_argument("--compare", nargs="+", required=name == "supplement",
                             help="Reference group followed by its comparators")
            cmd.add_argument("--other-level", help="Second observed level for fixed-mix standardization")
        if name == "start":
            cmd.add_argument("--plan", required=True, help="UTF-8 JSON file or - for stdin")
            cmd.add_argument("--max-requests", required=True, type=int, choices=range(6, 11))
            cmd.add_argument("--allow-search", action="store_true")
        if name == "run":
            cmd.add_argument("--allow-codex", action="store_true")
    args = parser.parse_args(argv)
    try:
        print(json.dumps(execute(args), allow_nan=False))
        return 0
    except (OSError, ImportError, ValueError, KeyError, TypeError, ArithmeticError) as exc:
        print(json.dumps({"error": str(exc)}), file=sys.stderr)
        return 2
