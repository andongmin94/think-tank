"""Unit checks, statistical sensitivity, literature comparison and one review-driven revision."""
import argparse
import json
from pathlib import Path
import sys

from _publication_files import digest_file, ensure_unlinked
from autoresearch import digest, write_atomic
from event_prepare import locked
from events import read, sha
import _event_analysis as event
import _study_history as history
import _scholar_model as model
import _study_paper as paper
import _study_stats as stats
import research
import study_literature as literature
import study_replication as replication
import study_revision as revision
import study_linkage as linkage
import study_holdout as holdout
import study_opportunities as opportunities
import study_fulltext as fulltext
from study_prepare import prepare, protocol, write

ROLES = {"author": "draft.md", "review": "review.md", "revise": "paper.md", "reassess": "final.md"}


def check_observations(project, plan_path, *, offline=False):
    obs = read(project / "study" / "observations.json")
    signature = obs.pop("sha256")
    if signature != digest(obs) or obs["question"] != research.read_project(project / "research.json")["question"]:
        raise ValueError("Observation units or project question changed")
    adapter = protocol(obs["plan"])
    if not offline and obs["adapter"] != digest_file(Path(adapter.__file__)):
        raise ValueError("The data adapter has changed")
    if plan_path:
        ensure_unlinked(plan_path)
        if json.loads(plan_path.read_text(encoding="utf-8-sig")) != obs["plan"]:
            raise ValueError("The data plan has changed")
        for config, s in zip(obs["plan"]["data"]["sources"], obs["sources"], strict=True):
            for name, f in zip(config["files"], s["files"], strict=True):
                raw = plan_path.parent / name
                ensure_unlinked(raw)
                if digest_file(raw) != f["sha256"]:
                    raise ValueError("A raw file has changed")
    obs["sha256"] = signature
    return obs


def analyze(folder, obs, create, replay):
    target = folder / "analysis.json"
    ensure_unlinked(target)
    if create and target.exists():
        raise ValueError("Analysis already exists. Use verify.")
    saved = None if create else read(target)
    rows = stats.analyze(obs)
    if obs["plan"]["design"] == "events":
        for i, src in enumerate(obs["sources"]):
            rows[i]["redraw"] = event.redraw(src) if create or replay else saved["rows"][i]["redraw"]
            if "history" in obs["plan"]:
                rows[i]["history"] = history.analyze(src, obs["plan"])
    record = dict(rows=rows, observations=obs["sha256"],
                  engine=[digest_file(Path(m.__file__)) for m in (stats, event)])
    if "history" in obs["plan"]:
        record["engine"].append(digest_file(Path(history.__file__)))
    record["sha256"] = digest(record)
    if create:
        write(target, record)
    elif record != saved:
        raise ValueError("The analysis is inconsistent with the observations")
    return rows


def diagnostics(obs, rows, refs, document, follow, scopes):
    plan = obs["plan"]
    summary = []
    for result in rows:
        if plan["design"] == "events":
            quality = (f"누락 {result['missing']:,}행 · 복수 키 {result['multiple']:,}명 · "
                       f"최소 추적 {result['coverage']:.2f}일 · {plan['gaps_minutes'][0]}분 기준 "
                       f"{paper.num(result['episode']['estimate'])}%p")
            unit = "%p"
        else:
            quality = (f"누락 {result['missing']:,}행 · 제외 {result['excluded']:,}단위 · 반복 측정 "
                       f"{result['repeated']:,}개 셀 · 행 가중 결과 {paper.num(result['weighted'])}")
            unit = plan["data"]["measure"]
        boot = result["bootstrap"]
        summary.append(dict(label=result["label"], rows=result["rows"], units=result["units"], unit=unit,
                            estimate=result["estimate"], quality=quality, interval=result["interval"],
                            bootstrap=boot["interval"], valid=boot["valid"], draws=boot["draws"]))
        if "history" in result:
            summary[-1]["history"] = result["history"]
    validation = obs.get("validation")
    extension = (validation or {}).get("extension", {})
    return dict(design=plan["design"], checks=summary, queries=plan["queries"],
                linkage=linkage.summaries(obs) if "linkage" in obs else [],
                replication=replication.summaries(validation) if validation else [],
                registered=extension.get("registered") or (validation["registered"] if validation else None),
                validation_mode=extension.get("mode"), predictions=extension.get("checks", []),
                prediction=validation["spec"]["prediction"] if validation else None,
                population=paper.population(plan), unit_note=plan.get("unit_note"),
                history=plan.get("history"), uncovered=literature.uncovered(plan, refs),
                records=len(document["records"]) if document else 0,
                prior=[dict(title=r["title"], url=r["url"], id=r["id"],
                            scope=scopes.get(r["id"], {}).get("scope"), signals=r["signals"],
                            pages=len(r.get("full", {}).get("page_hashes", [])),
                            locations=[v["page"] for v in r.get("full",{}).get("passages",[])]) for r in refs],
                followup=follow.get("tables") if follow else None)


def unit_influence(obs):
    if obs["plan"]["design"] != "events":
        return stats.follow_up(obs, "influence")
    results = []
    for src in obs["sources"]:
        counts = event.table(src["selected"][0])
        values, missing = [], 0
        for cell, n in counts.items():
            reduced = counts.copy()
            reduced[cell] -= 1
            value = event.optional(+reduced)
            if value is None:
                missing += n
            else:
                values.append(value)
        results.append(dict(units=counts.total(), undefined=missing,
                            low=min(values, default=None), high=max(values, default=None)))
    return results


def post_review(folder, obs, rows, answer, create, *, add_influence=False):
    # Only the identifier is executable. The referee cannot supply code or additional data paths.
    choice = answer["experiment"]
    if choice == "influence":
        results = unit_influence(obs)
    elif choice == "history_screen" and "history" in obs["plan"]:
        results = [history.screening_effect(src) for src in obs["sources"]]
    else:
        results = stats.follow_up(obs, choice)
    record = dict(choice=choice, basis=digest(answer), observations=obs["sha256"], results=results)
    path = folder / "followup.json"
    if create:
        write(path, record)
    elif read(path) != record:
        raise ValueError("Follow-up no longer matches the original decision and observations")
    blocks = []
    for x, src, result in zip(rows, obs["sources"], record["results"], strict=True):
        blocks.append(paper.extra_details(obs["plan"], x["label"], choice, result))
        if choice == "timeouts":
            blocks.append(paper.episode_table(obs["plan"], src, result))
    supplement = folder / "influence.json"
    ensure_unlinked(supplement)
    if add_influence or supplement.exists():
        if choice == "influence":
            raise ValueError("Influence was already the selected experiment")
        extra = dict(choice="influence", basis=digest(record), results=unit_influence(obs))
        if add_influence:
            write(supplement, extra)
        elif read(supplement) != extra:
            raise ValueError("The supplementary influence check changed")
        blocks.append("## Supplementary influence check\n\nWe also examined dependence on individual "
                      "units after the initial review. This post hoc check is separate from the recorded experiment.")
        for x, result in zip(rows, extra["results"], strict=True):
            blocks.append(paper.extra_details(obs["plan"], x["label"], "influence", result))
    record["tables"] = "\n\n".join(blocks)
    return record


def correct_narrative(answer, edit):
    if set(edit) != {"section", "before", "after"}:
        raise ValueError("Specify a section and the exact text before and after correction")
    section, before, after = edit["section"], edit["before"], edit["after"]
    if (section not in ("opening", "takeaway", "introduction", "discussion", "limitations", "conclusion")
            or not all(isinstance(v, str) and v.strip() and v.isprintable() for v in (before, after))
            or before == after or answer[section].count(before) != 1):
        raise ValueError("Expected a single unambiguous narrative correction")
    return {**answer, section: answer[section].replace(before, after, 1)}


def evaluate(project, obs, rows, command, consent, *, source_folder=None, input_path=None, previous=None,
             linked=None):
    folder, plan = project / "study", obs["plan"]
    literature_path = (source_folder or folder) / "literature.json"
    ensure_unlinked(literature_path)
    if command == "search":
        if source_folder:
            raise ValueError("A replication uses the frozen original bibliography")
        if consent != digest(plan["queries"]):
            raise ValueError("Confirm the displayed public queries")
        literature.collect(folder, plan)
    doc = read(literature_path) if literature_path.exists() else None
    refs = literature.candidates(plan, doc) if doc else []
    if command == "evidence":
        fulltext.attach(folder, input_path, doc)
    evidence = linked[1] if linked else (previous/"study" if previous else folder)
    if (evidence / "fulltext.json").exists() or command == "check-texts":
        refs = fulltext.enriched(evidence, refs, doc, input_path if command == "check-texts" else None)
    design = "history" if "history" in plan else plan["design"]
    correction = folder / "correction.json"
    ensure_unlinked(correction)
    if command == "correct" and (not (folder / "paper.md").is_file() or correction.exists()
            or any((folder / name).exists() for name in ("paper.pdf", "reassess.request.json",
                                                        "reassess.json", "final.md"))):
        raise ValueError("Correct the revision once before reassessment or PDF export")
    if correction.exists() and not (folder / "revise.json").is_file():
        raise ValueError("Missing original revision")
    if command == "influence" and (not (folder / "review.md").is_file()
                                   or (folder / "revise.request.json").exists()):
        raise ValueError("Add the influence check after review and before requesting revision")
    scopes = {}
    n = len(doc["records"]) if doc else 0
    manuscript = None
    first = latest = follow = selected = typeset = None
    if linked:
        prior = linked[0]/"study"
        if (prior/"reassess.json").exists():
            first = read(prior/"reassess.json")["response"]
        follow = {"linkage": True}
        if "holdout" in obs:
            follow["holdout"] = True
        if "opportunities" in obs:
            follow["opportunities"] = True
        if (evidence/"review.json").exists():
            initial = read(evidence/"review.json")["response"]
            follow.update(post_review(evidence, obs, rows, initial, False))
        manuscript = paper.article(obs, rows, refs, follow=follow, retrieved=n)
    elif previous:
        first = read(evidence/"reassess.json")["response"]
        initial = read(evidence/"review.json")["response"]
        follow = post_review(evidence, obs, rows, initial, False)
        follow["extension"] = paper.extension_sections(obs["validation"])
        manuscript = (evidence/"paper.md").read_text(encoding="utf8")
        if sha(paper.prompt("reassess", design, refs, manuscript)) != read(evidence/"reassess.request.json")["input"]:
            raise ValueError("Previous manuscript changed")
    else:
        manuscript = paper.article(obs, rows, refs, retrieved=n)
    next_stage, token = None, None
    # Missing, edited or out-of-order records must never trigger a second account request.
    for role, name in ROLES.items():
        if (previous or linked) and role in ("author", "review"):
            continue
        attempt = folder / (role + ".request.json")
        saved = folder / (role + ".json")
        output = folder / name
        for path in (attempt, saved, output):
            ensure_unlinked(path)
        if not attempt.exists() and command != role:
            if saved.exists() or output.exists():
                raise ValueError("Missing model receipt")
            if next_stage is None:
                next_stage = role
                if linked and not refs:
                    next_stage = "unresolved"
                elif not doc:
                    next_stage, token = "search", digest(plan["queries"])
                elif not refs:
                    next_stage = "unresolved"
                else:
                    token = sha(paper.prompt(role, design, refs, manuscript, first, follow))
            continue
        if next_stage is not None or not refs:
            raise ValueError("Missing prerequisite evidence or earlier stage")
        prompt = paper.prompt(role, design, refs, manuscript, first, follow)
        fingerprint = sha(prompt)
        # Old signed requests predate the shared prompt/schema menu. Replay the actual submitted bytes only.
        if role == "review" and command != role and read(attempt).get("input") != fingerprint:
            fingerprint = sha(paper.prompt(role, design, refs, manuscript, first, follow,
                                           review_options=stats.experiments(design)))
        schema = paper.schema(role, design, refs)
        if command == role:
            if consent != fingerprint:
                raise ValueError("Verify and approve this exact input first")
            if any(p.exists() for p in (attempt, saved, output)):
                raise ValueError("Account attempt already recorded. No retry.")
            write(attempt, dict(role=role, input=fingerprint))
            answer = model.request(prompt, schema, project, batched=True)
            write(saved, dict(response=answer, sha256=digest(answer)))
        if read(attempt) != dict(role=role, input=fingerprint):
            raise ValueError("Submitted content changed")
        if not saved.exists():
            raise ValueError("Incomplete model call. No automatic retry.")
        receipt = read(saved)
        answer = receipt["response"]
        model.validate_response(answer, schema)
        if digest(answer) != receipt["sha256"]:
            raise ValueError("Changed model answer")
        if role in ("author", "revise"):
            scopes = answer["comparison"]
            manuscript = rendered = paper.article(obs, rows, refs, answer, follow, n)
            if role == "revise" and (command == "correct" or correction.exists()):
                if command == "correct":
                    if output.read_bytes() != rendered.encode("utf-8"):
                        raise ValueError("Cannot overwrite an edited manuscript")
                    record = dict(original=sha(rendered), edit=read(input_path))
                else:
                    record = read(correction)
                if record["original"] != sha(rendered):
                    raise ValueError("Correction refers to another revision")
                answer = correct_narrative(answer, record["edit"])
                model.validate_response(answer, schema)
                manuscript = rendered = paper.article(obs, rows, refs, answer, follow, n)
                if command == "correct":
                    write(correction, record)
                    write_atomic(output, rendered.encode("utf-8"), new=False)
            # Preserve the exact manuscript reviewed under a previous rounding convention.
            if plan["design"] == "events" and not obs.get("rate_format"):
                display = paper.article(dict(obs, rate_format="adaptive"), rows, refs, answer, follow, n)
                typeset = display if display != manuscript else None
            selected = name
        else:
            latest = answer
            rendered = paper.report(answer)
            if role == "review":
                first = answer
                follow = post_review(folder, obs, rows, answer, command == role,
                                     add_influence=command == "influence")
        if command == role:
            write_atomic(output, rendered.encode("utf-8"), new=True)
        elif output.read_bytes() != rendered.encode("utf-8"):
            raise ValueError("Manuscript or referee record changed")
    if first is None and any((folder / name).exists() for name in ("followup.json", "influence.json")):
        raise ValueError("Orphaned follow-up")
    return dict(article=manuscript, typeset=typeset, authored=bool(selected), manuscript=selected, review=latest,
                first_review=first, next_stage=next_stage, token=token, sources=[],
                audit=diagnostics(obs, rows, refs, doc, follow, scopes))


def compare_linkage(project, command, plan, consent, replay, *, spec=None, reg=None):
    folder = project/"study"
    create = command == "linkage"
    if spec:
        parent = Path(spec["linkage"])
        if not parent.is_absolute() or not (parent/"study/linkage.json").is_file() or parent == project:
            raise ValueError("Identify a reviewed record linkage study")
        if command == "register":
            if folder.exists() and any(folder.iterdir()):
                raise ValueError("Register in an empty study")
            if not (parent/"study/reassess.json").exists() or not execute(parent,"verify")["audit"]["adapter_current"]:
                raise ValueError("Verify the previous reassessment and its adapter")
        elif command not in ("validate","pool-keys","verify","check-texts","revise","correct","reassess"):
            raise ValueError("A holdout uses one validation, revision and reassessment")
        previous = Path(replication.checked(parent/"study/linkage.json")["previous"])
    elif create:
        if (folder.exists() and any(folder.iterdir())) or plan.name != "research.json":
            raise ValueError("Select the source research.json from a new empty study")
        ensure_unlinked(plan)
        previous = plan.resolve().parent
        if previous == project.resolve() or (previous/"study/linkage.json").exists():
            raise ValueError("Select the original event study or its follow-up")
        if not execute(previous, "verify")["audit"]["adapter_current"]:
            raise ValueError("Use the original data adapter")
    else:
        if command not in ("verify","check-texts","revise","correct","reassess"):
            raise ValueError("This study uses frozen evidence and a single revision and reassessment")
        previous = Path(replication.checked(folder/"linkage.json")["previous"])
    raw = plan if command=="verify" and not spec else None
    obs, base, evidence, samples = linkage.load(previous, raw, check_observations)
    if obs["plan"]["design"] != "events":
        raise ValueError("Paired linkage comparisons require an event study")
    rows = analyze(base, obs, False, replay)
    question = research.read_project(project/"research.json")["question"]
    obs["question"] = research.read_project(parent/"research.json")["question"] if spec else question
    obs["linkage"] = linkage.differences(obs, rows, samples)
    linkage.freeze(parent if spec else project, previous, obs, base, evidence, create)
    current = obs["adapter"] == digest_file(Path(protocol(obs["plan"]).__file__))
    if not current and command != "verify":
        raise ValueError("Use the original data adapter")
    if spec:
        obs["question"] = question
        obs["linkage_symbol"] = "J"
        files, end = holdout.archive(previous, obs, samples)
        reviewed = "reviewed" in spec
        if command == "register":
            if reviewed:
                opportunities.bind(project,plan,spec,question,obs,files,end)
            else:
                holdout.register(project,plan,spec,question,obs,files,end)
            reg = replication.checked(folder/"registration.json")
        if (reg["parent"] != holdout.receipts(parent) or reg["question"] != question
                or reg["fixed"] != holdout.definitions({k:v for k,v in spec.items() if k!="reviewed"},obs,end)
                or reg["end"] != end):
            raise ValueError("Linked study or holdout definitions changed")
        if reviewed:
            if opportunities.previous(spec)[2]!=reg["reviewed"]:
                raise ValueError("Earlier external test or review changed")
            if command=="pool-keys":
                raise ValueError("Use only unpooled observations in the external gap validation")
        if command == "validate":
            if reviewed:
                opportunities.reduce(project,plan,reg,previous,obs,samples,files)
            else:
                holdout.reduce(project, plan, reg, obs, files)
        if not (folder/"validation.json").exists():
            if command not in ("register","verify"):
                raise ValueError("Complete registered validation before writing")
            info = diagnostics(obs,rows,[],None,None,{})
            holdout.audit(info,reg)
            if reviewed:
                info["validation_mode"]="opportunities"
            return dict(article=info["prediction"], authored=False, audit=info, sources=[],
                        next_stage="validate", token=None)
        if command=="pool-keys":
            holdout.pool_keys(project,plan,reg,obs,files)
        if reviewed:
            opportunities.attach(project,reg,obs,files,plan if command=="verify" else None)
            parent = Path(spec["reviewed"])
        else:
            holdout.attach(project,reg,obs,files,plan if command=="verify" else None)
    result = evaluate(project, obs, rows, command, consent, source_folder=base,
                      input_path=plan, linked=(parent if spec else previous,evidence))
    if spec:
        holdout.audit(result["audit"],reg,obs["holdout"])
        if reviewed:
            opportunities.audit(result["audit"],obs,rows)
            result.update(opportunities.aggregate(obs, reg))
    result["audit"]["adapter_current"] = current
    if not current:
        result.update(next_stage=None, token=None)
    return result


def execute(project, command, *, plan=None, consent=None, replay=False):
    with locked(project):
        if command == "linkage" or (project/"study/linkage.json").exists():
            return compare_linkage(project, command, plan, consent, replay)
        if command == "prepare":
            return prepare(project, plan)
        folder = project / "study"
        previous = source_folder = None
        if command=="pool-keys" and (not (folder/"registration.json").exists() or
                "linkage" not in replication.checked(folder/"registration.json")["spec"]):
            raise ValueError("Select a registered linkage holdout")
        if command == "register":
            spec = read(plan)
            if "linkage" in spec:
                return compare_linkage(project,command,plan,consent,replay,spec=spec)
            if "previous" in spec:
                if folder.exists() and any(folder.iterdir()):
                    raise ValueError("Register in an empty study")
                prior = Path(spec["previous"])
                if not prior.is_absolute() or not (prior/"study"/"reassess.json").is_file():
                    raise ValueError("A completed earlier reassessment is required")
                if not execute(prior, "verify")["audit"]["adapter_current"]:
                    raise ValueError("Use the original adapter for a continuation")
                revision.register(project, spec)
            else:
                replication.register(project, plan)
        if (folder / "registration.json").exists():
            reg = replication.checked(folder / "registration.json")
            if "linkage" in reg["spec"]:
                return compare_linkage(project,command,plan,consent,replay,spec=reg["spec"],reg=reg)
            if "previous" in reg["spec"]:
                if command in ("author", "review", "influence", "evidence"):
                    raise ValueError("Revision uses the existing review and evidence")
                previous, obs, source_folder = revision.parent(project, reg)
            if command == "validate":
                if previous:
                    revision.reduce(project, plan, reg, previous, obs)
                else:
                    replication.reduce(project, plan)
            if command in {"prepare", "run", "search"}:
                raise ValueError("Follow-up cannot modify the original analysis")
            if not (folder / "validation.json").exists():
                if command not in ("register", "verify"):
                    raise ValueError("Complete the registered validation first")
                if not previous:
                    source_folder, obs = replication.baseline(reg)
                audit = diagnostics(obs, analyze(source_folder, obs, False, False), [], None, None, {})
                spec = reg["spec"]
                if previous:
                    audit.update(validation_mode=spec["mode"], prediction=spec["availability"],
                                 predictions=revision.conditions(spec, obs["validation"]["results"]))
                else:
                    audit.update(prediction=spec["prediction"])
                audit.update(registered=reg["registered"])
                return dict(article=audit["prediction"], authored=False, audit=audit, sources=[],
                            next_stage="validate", token=None)
            raw = plan if command in ("verify", "counts") else None
            if previous:
                obs = revision.load(project, reg, previous, obs, raw)
            else:
                obs, source_folder = replication.load(project, raw)
        else:
            if command == "validate":
                raise ValueError("Register the plan before validation")
            obs = check_observations(project, plan if command == "verify" else None, offline=command == "verify")
        rows = analyze(source_folder or folder, obs, command == "run", replay)
        result = evaluate(project, obs, rows, command, consent, source_folder=source_folder,
                          input_path=plan, previous=previous)
        if command == "counts":
            import study_counts
            study_counts.export(project, obs, rows, plan)
        elif command == "verify" and source_folder and (folder / "counts.md").exists():
            import study_counts
            ensure_unlinked(folder / "counts.md")
            if (folder / "counts.md").read_text(encoding="utf8") != study_counts.transitions(obs, rows):
                raise ValueError("Changed follow-up transition tables")
        if previous and (folder / "counts.md").is_file():
            import study_counts
            check = study_counts.crossing_check(obs["validation"]["extension"])
            if check:
                lo, hi = check["bounds"]
                sensitive = any(item[-1] != check["met"] for item in check["changes"])
                result["audit"]["replication"].append(
                    f"본문 외 보충 검산 · 전이율 A−B {paper.precise(check['difference'])}%p · "
                    f"보수적 95% 구간 {paper.precise(lo)}~{paper.precise(hi)}%p · "
                    + ("한 건으로 판정 변경 가능" if sensitive else "한 건 변경에도 판정 유지"))
        # Reading archived aggregates never invokes the old reducer. New stages require its exact match.
        current = obs["adapter"] == digest_file(Path(protocol(obs["plan"]).__file__))
        result["audit"]["adapter_current"] = current
        if not current:
            result.update(next_stage=None, token=None)
        return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    inputs = ("prepare", "counts", "linkage", "register", "validate", "pool-keys", "evidence", "check-texts", "correct")
    parser.add_argument("command", choices=[*inputs, "run", "verify", "search", "influence", *ROLES])
    parser.add_argument("project", type=Path)
    parser.add_argument("--plan", type=Path)
    parser.add_argument("--replay", action="store_true")
    parser.add_argument("--allow-codex", metavar="PROMPT_SHA256")
    parser.add_argument("--allow-search", metavar="QUERIES_SHA256")
    args = parser.parse_args()
    if ((args.command in ROLES) != bool(args.allow_codex) or (args.command == "search") != bool(args.allow_search)
            or args.command in inputs and not args.plan
            or args.plan and args.command not in (*inputs, "verify")
            or args.replay and args.command != "verify"):
        parser.error("Check stage, plan and authorization options")
    try:
        result = execute(args.project, args.command, plan=args.plan, replay=args.replay,
                         consent=args.allow_codex or args.allow_search)
        print(json.dumps(result, allow_nan=False))
    except (OSError, ValueError, TypeError, KeyError, IndexError, ArithmeticError) as exc:
        print(json.dumps({"error": str(exc)}), file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
