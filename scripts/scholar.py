"""Question-led literature search, independent restricted experiments and paper drafting."""

import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
import sys

from _publication_files import digest_file, ensure_unlinked
from autoresearch import digest, lock_project, write_atomic
import research
import _scholar_data as data
import _scholar_evidence as evidence
import _scholar_reading as reading
import _scholar_model as model
import _scholar_runtime as runtime
import _scholar_sources as sources

STATE = "scholar.json"
ARTIFACTS = ("experiment.py", "replicate.py", "results.json", "references.bib", "paper.md")
SCRIPTS = ("scholar.py", "_scholar_evidence.py", "_scholar_model.py", "_scholar_runtime.py",
           "_scholar_sources.py", "research.py", "autoresearch.py", "_publication_files.py",
           "_research_models.py", "_codex_study.py", "_quadrature.py")
DEEP_SCRIPTS = ("_scholar_public.py", "_scholar_reading.py", "_scholar_data.py")
# Canonical SHA-256 of the complete 11-file manifest in Git 6d0d153.
V1_MANIFEST = "dddcf65275e07d02bc60c7011f51588ab39a79b21696f4a1c0e49dda0c71362b"
# Only completed studies from Git d77d6bc used the legacy excerpt policy.
EXCERPT_MANIFEST = "b8bbef9665f1e7c16e3161e5d250be5bb2381081167fb857aab0633e23cf578f"
FULL_TEXT_NOTICE = ("새 연구의 --allow-full-text는 Europe PMC·PMC와 arXiv의 공개 본문을 조사하고 "
                    "설계·검토 시 Codex에 본문 전체(최대 2편, 절 텍스트 합계 280,000자)를 전송합니다. "
                    "초안 작성·교정에는 채택한 인용과 주변 문맥만 보냅니다.")
PHASE = {"dataset": "공개 데이터 탐색과 검증", "query": "공개 문헌 검색어 설계", "search": "공개 학술 문헌 검색", "design": "근거 대조와 실험 설계",
         "experiment": "실험 코드 작성", "replicate": "독립 검산 코드 작성", "check": "제한 실행과 지표 검증",
         "draft": "근거 기반 원고 작성", "review": "근거와 초안 검토", "revise": "원고 교정과 인용 확인",
         "completed": "논문 초안 완성", "inconclusive": "판단 유보", "budget_exhausted": "요청 한도 도달"}


def initial(question, *, version=2, allow_data=False, legacy=None):
    if len(question) > 2000:
        raise ValueError("연구 질문을 2,000자 이내로 줄여 주세요.")
    if type(version) is not int or version not in (1, 2) or type(allow_data) is not bool:
        raise ValueError("지원하지 않는 연구 버전 또는 데이터 설정입니다.")
    state = {"schema_version": version, "question": question, "status": "running", "phase": PHASE["query"],
             "next": "query", "codex_requests": 0, "max_requests": 10, "search_requests": 0,
             "steps": [], "sources": [], "conclusion": ""}
    if version == 1:
        if digest(legacy) != V1_MANIFEST:
            raise ValueError("v1 연구 코드 해시가 기준 버전 6d0d153과 다릅니다.")
        for name in SCRIPTS[4:]:  # The four scholar implementation files changed for v2.
            if digest_file(Path(__file__).with_name(name)) != legacy[name]:
                raise ValueError(f"v1 연구의 공용 도구가 변경되었습니다. {name}")
        state["code_sha256"] = legacy
    else:
        state.update(allow_data=allow_data, review_sources={}, dataset=None,
                     code_sha256={name: digest_file(Path(__file__).with_name(name))
                                  for name in SCRIPTS + DEEP_SCRIPTS})
    return state


def latest(state, key):
    return next((s["response"] for s in reversed(state["steps"]) if s["key"] == key), None)


def context(state):
    """Build each request from an allowlist. The verifier never sees the other program or its values."""
    key = state["next"]
    payload = {"question": state["question"]}
    if state["schema_version"] == 2:
        payload["schema_version"] = 2
        if key in ("design", "draft", "review", "revise"):
            review = state["review_sources"]
            if key in ("draft", "revise") and review.get("body_mode") == "complete":
                payload["review_sources"] = reading.context(review, evidence=latest(state, "design")["evidence"])
            else:
                payload["review_sources"] = reading.context(review)
        if state["dataset"] is not None:
            payload["dataset"] = data.context(state["dataset"])
    if key == "query":
        return payload
    payload["papers"] = [{field: p[field] for field in (
        "id", "title", "abstract", "year", "authors", "venue", "doi", "url", "provider")} for p in state["sources"]]
    design = latest(state, "design")
    if key in ("design", "experiment", "replicate"):
        guide = runtime.GUIDE
        if "dataset" in payload:
            guide = guide.replace("experiment(papers)", "experiment(papers, rows)")
        payload.update(language=guide, tolerance=evidence.TOLERANCE)
        if key == "design":
            if design:
                payload.update(previous_design=design, error=design_issue(state, design))
        else:
            payload["design"] = design
            if previous := latest(state, key):
                payload.update(previous_implementation=previous, error=latest(state, "check")["errors"][key])
        return payload
    payload.update(design=design, comparison=latest(state, "check"), experiment=latest(state, "experiment"),
                   replicate=latest(state, "replicate"))
    if key in ("review", "revise"):
        article = latest(state, "revise") or latest(state, "draft")
        payload.update(draft=article, format_issue=evidence.check_article(article, design))
    if key == "revise":
        payload["review"] = latest(state, "review")
    return payload


def design_issue(state, design):
    return evidence.check_design(design, state["sources"], state.get("review_sources"), state.get("dataset"))


def finish(state, status, reason):
    state.update(status=status, next=None, phase=PHASE[status], conclusion=reason)


def advance(state, response=None):
    """One deterministic transition. No external requests, even during replay."""
    key = state["next"]
    deep = state["schema_version"] == 2
    if key in model.SCHEMAS:
        model.validate(key, response, deep=deep)
    step = {"index": len(state["steps"]) + 1, "key": key, "stage": PHASE[key]}
    if response is not None:
        step["response"] = response
    if key == "query":
        queries = response["queries"]
        if (not 1 <= len(queries) <= 3 or len(set(queries)) != len(queries)
                or any(not 2 <= len(q.strip()) <= 120 or not q.isprintable()
                       or q.strip().casefold() == state["question"].strip().casefold()
                       or re.search(r"[@\\/:?]|www\.|\d{8,}", q, re.I) for q in queries)):
            raise ValueError("식별 정보와 경로를 제외한 공개 검색어 1~3개가 필요합니다.")
        summary, following = " · ".join(queries), "search"
        if deep:
            origins, terms = response["origins"], response["dataset_queries"]
            if (not 1 <= len(origins) <= 2 or len(terms) > 3
                    or any(not 2 <= len(q.strip()) <= 120 or not q.isprintable()
                           or q.strip().casefold() == state["question"].strip().casefold()
                           or re.search(r"[@\\/:?]|www\.|\d{8,}", q, re.I) for q in origins + terms)):
                raise ValueError("원논문 검색어 1~2개와 필요한 공개 데이터 검색어만 입력하세요.")
            summary += " / 원논문 " + " · ".join(origins)
            if terms:
                summary += " / 데이터 " + " · ".join(terms)
                if not state["allow_data"]:
                    finish(state, "inconclusive", "관측 자료가 필요하지만 공개 데이터 검색·사용에 동의하지 않아 중단했습니다.")
    elif deep and key in ("search", "dataset") and response is not None:
        if set(response) != {"error"} or not isinstance(response["error"], str) or not response["error"]:
            raise ValueError("검색 실패 기록이 올바르지 않습니다.")
        summary = PHASE[key] + " 실패. " + response["error"]
        finish(state, "inconclusive", summary)
    elif key == "search":
        records = state["sources"]
        if deep:
            reading.validate(records, state["review_sources"])
        else:
            sources.validate(records)
        count = sum(bool(p["abstract"]) for p in records)
        summary, following = f"문헌 {len(records)}건을 보존했습니다. 초록 {count}건, 서지만 {len(records)-count}건입니다.", "design"
        if deep:
            review = state["review_sources"]
            summary = (f"문헌 {len(records)}건, 초록 {count}건, 본문 {len(review.get('texts', []))}건, "
                       f"인용 관계 {len(review.get('links', []))}건, 원논문 후보 {len(review.get('candidates', []))}건입니다.")
            if latest(state, "query")["dataset_queries"]:
                following = "dataset"
    elif key == "dataset":
        dataset = state["dataset"]
        data.validate(dataset)
        summary = f"{dataset['title']} · {dataset['row_count']}행, {len(dataset['columns'])}열 · {dataset['license']}"
        following = "design"
    elif key == "design":
        issue = design_issue(state, response)
        if issue:
            summary, following = issue, "design"
            if response["kind"] == "unsupported" or latest(state, "design"):
                finish(state, "inconclusive", issue)
        else:
            summary = f"{len(response['evidence'])}건의 구절을 확인하고 {len(response['metrics'])}개 지표를 등록했습니다. "
            summary, following = summary + response["method"], "experiment"
    elif key in ("experiment", "replicate"):
        summary = response["approach"]
        check = latest(state, "check")
        need_replica = not check or "replicate" in check["errors"]
        following = "replicate" if key == "experiment" and need_replica else "check"
    elif key == "check":
        result = evidence.compare(latest(state, "design"), state["sources"],
                                  latest(state, "experiment"), latest(state, "replicate"), state.get("dataset"))
        step["response"] = result
        if result["passed"]:
            summary = "두 구현을 각각 두 번 실행해 지표를 대조했습니다. " + ", ".join(
                f"{k}={v}" for k, v in result["values"]["experiment"].items())
            following = "draft"
        else:
            summary = "검산 실패. " + " ".join(dict.fromkeys(result["errors"].values()))
            following = "experiment" if "experiment" in result["errors"] else "replicate"
            if latest(state, "check"):
                finish(state, "inconclusive", summary)
    elif key == "draft":
        summary, following = "검증된 실험 결과로 초안을 작성했습니다. " + response["title"], "review"
    elif key == "review":
        summary, following = response["critique"], "revise"
        if response["verdict"] == "inconclusive":
            finish(state, "inconclusive", summary)
    elif key == "revise":
        plan = latest(state, "design")
        issue = evidence.check_article(response, plan)
        if issue:
            summary, following = "원고 근거 검사 실패. " + issue, "revise"
            if latest(state, "revise"):
                finish(state, "inconclusive", summary)
        else:
            summary = "교정된 원고의 지표와 인용을 보존한 실험·문헌에 연결했습니다."
            numbers = latest(state, "check")["values"]["experiment"]
            finish(state, "completed", evidence.TOKEN.sub(lambda m: str(numbers[m[1]]), response["conclusion"]))
    else:
        raise ValueError("진행할 연구 단계가 없습니다.")
    step["summary"] = summary
    state["steps"].append(step)
    if state["status"] == "running":
        state.update(next=following, phase=PHASE[following])


def exhausted(state):
    key = state["next"]
    return ((key in model.SCHEMAS and state["codex_requests"] >= state["max_requests"])
            or (key in ("search", "dataset") and state["search_requests"] >= 2))


def stop_for_budget(state):
    finish(state, "budget_exhausted", f"{state['phase']}에 필요한 요청 한도를 소진해 원고 작성을 중단했습니다.")


def outputs(state):
    """Rebuild the fixed deliverables without trusting filenames from a checkpoint."""
    checks = [s["response"] for s in state["steps"] if s["key"] == "check"]
    files = {}
    if not checks or (not checks[-1]["passed"] and state["status"] == "running"):
        return files
    plan = latest(state, "design")
    result = {"kind": plan["kind"], "metrics": plan["metrics"], "tolerance": evidence.TOLERANCE,
              "attempts": checks, "verified": checks[-1]["passed"]}
    if state.get("dataset") is not None:
        result.update(dataset_sha256=state["dataset"]["sha256"], download_sha256=state["dataset"]["download_sha256"],
                      row_count=state["dataset"]["row_count"],
                      missing_data=plan["missing_data"])
    files["results.json"] = research.serialize(result)
    if result["verified"]:
        for key in ("experiment", "replicate"):
            files[key + ".py"] = latest(state, key)["code"]
    if state["status"] == "completed":
        paper, refs = evidence.render(state["question"], state["sources"], plan, checks[-1],
                                      latest(state, "revise"), latest(state, "query")["queries"],
                                      state.get("review_sources"), state.get("dataset"), latest(state, "query").get("origins"))
        files.update({"references.bib": refs, "paper.md": paper})
    return {name: text.encode("utf-8") for name, text in files.items()}


def check_files(project, expected, *, publish=()):
    folder = project / "scholar"
    if folder.exists() and not folder.is_dir():
        raise ValueError("scholar 경로에 폴더가 아닌 파일이 있습니다.")
    for name in ARTIFACTS:
        path = folder / name
        ensure_unlinked(path)
        if path.exists():
            if name not in expected or not path.is_file() or path.read_bytes() != expected[name]:
                raise ValueError(f"기존 파일이 있거나 내용이 달라졌습니다. scholar/{name}")
        elif name in expected:
            if name not in publish:
                raise ValueError(f"연구 산출물이 누락되었습니다. scholar/{name}")
            folder.mkdir(exist_ok=True)
            write_atomic(path, expected[name], new=True)


def checkpoint(project, state, *, new=False):
    data = research.serialize({**state, "state_sha256": digest(state)})
    write_atomic(project / STATE, data.encode("utf-8"), new=new)


def save(project, state, *, new=False):
    files = outputs(state)
    # Only a recorded unfinished write may recreate a missing file on resume.
    pending = sorted(files.keys() - state.get("artifacts", {}).keys())
    state["artifacts"] = {k: hashlib.sha256(v).hexdigest() for k, v in files.items()}
    if pending:
        state["pending"] = pending
    checkpoint(project, state, new=new)
    check_files(project, files, publish=pending)
    if pending:
        del state["pending"]
        checkpoint(project, state)


def replay(state, base):
    """Reconstruct the decisions from recorded answers and recompute all comparison attempts."""
    for saved in state["steps"]:
        key = base["next"]
        if key != saved["key"]:
            raise ValueError("연구 단계 순서가 달라졌습니다.")
        if key == "search":
            base["sources"] = state["sources"]
            if state["schema_version"] == 2:
                base["review_sources"] = state["review_sources"]
        if key == "dataset":
            base["dataset"] = state["dataset"]
        recorded = key in model.SCHEMAS or (state["schema_version"] == 2 and key in ("search", "dataset"))
        advance(base, saved.get("response") if recorded else None)
        if base["steps"][-1] != saved:
            raise ValueError(f"{saved['index']}단계 재계산 결과가 일치하지 않습니다.")
    for key in ("codex_requests", "search_requests", "started_at", "python", "platform", "artifacts"):
        base[key] = state[key]
    if exhausted(base) and state["status"] == "budget_exhausted":
        stop_for_budget(base)
    if digest(base) != digest(state):
        raise ValueError("저장된 판단이나 결론이 재검산 결과와 다릅니다.")


def load(project, question, args):
    verify = args.command == "verify"
    state = json.loads((project / STATE).read_text(encoding="utf-8"))
    if not isinstance(state, dict) or state.pop("state_sha256", None) != digest(state):
        raise ValueError("scholar.json이 손상되었거나 변경되었습니다.")
    base = initial(question, version=state["schema_version"], allow_data=state.get("allow_data", False),
                   legacy=state["code_sha256"])
    if (verify and state["schema_version"] == 2 and state["status"] == "completed"
            and isinstance(state["review_sources"], dict) and "body_mode" not in state["review_sources"]
            and digest(state["code_sha256"]) == EXCERPT_MANIFEST):
        # Keep all shared dependencies pinned and replay the original reading scope below.
        for name in ("scholar.py", "_scholar_model.py", "_scholar_reading.py"):
            base["code_sha256"][name] = state["code_sha256"][name]
    for key in ("schema_version", "question", "code_sha256", "max_requests"):
        if state[key] != base[key]:
            raise ValueError(f"연구 질문, 도구 버전 또는 예산이 변경되었습니다. {key}")
    if not verify:
        if state["schema_version"] == 2:
            if not args.allow_full_text or args.allow_data != state["allow_data"]:
                raise ValueError("시작할 때와 같은 동의 옵션을 사용하세요. " + FULL_TEXT_NOTICE)
        elif args.allow_full_text or args.allow_data:
            raise ValueError("v1 연구는 기존 --allow-codex --allow-search 옵션만 사용하세요.")
    calls = sum(s["key"] in model.SCHEMAS for s in state["steps"])
    searches = sum(s["key"] in ("search", "dataset") for s in state["steps"])
    if not (calls <= state["codex_requests"] <= 10 and searches <= state["search_requests"] <= 2):
        raise ValueError("요청 기록과 예산이 일치하지 않습니다.")
    if state["schema_version"] == 2:
        if state["sources"] or state["review_sources"]:
            reading.validate(state["sources"], state["review_sources"])
        if state["dataset"] is not None:
            if not state["allow_data"]:
                raise ValueError("데이터 동의 기록이 일치하지 않습니다.")
            data.validate(state["dataset"])
    elif state["sources"]:
        sources.validate(state["sources"])
    if verify and "pending" in state:
        raise ValueError("산출물 기록이 중단되었습니다. run으로 재개한 뒤 검산하세요.")
    if verify or (state["schema_version"] == 1 and "pending" not in state):
        replay(state, base)
    files = outputs(state)
    if {k: hashlib.sha256(v).hexdigest() for k, v in files.items()} != state["artifacts"]:
        raise ValueError("산출물 해시가 기록과 일치하지 않습니다.")
    pending = state.pop("pending", [])
    check_files(project, files, publish=pending)
    if pending:
        checkpoint(project, state)
    return state, bool(pending)


def one_step(project, state):
    if state["status"] != "running":
        raise ValueError("이미 종료된 연구입니다. verify로 기록을 확인하세요.")
    if exhausted(state):
        stop_for_budget(state)
    else:
        key = state["next"]
        response = None
        if key in model.SCHEMAS:
            state["codex_requests"] += 1
            save(project, state)  # Reserve the attempt before sending, including interrupted requests.
            response = model.ask(key, context(state), project)
        elif key in ("search", "dataset"):
            query = latest(state, "query")
            if key == "dataset" and not (state.get("allow_data") and query["dataset_queries"]):
                raise ValueError("요청한 자료와 데이터 승인 기록이 필요합니다.")
            state["search_requests"] += 1
            save(project, state)
            if state["schema_version"] == 1:
                state["sources"] = sources.search(query["queries"])
            else:
                try:
                    if key == "search":
                        records, review = reading.search(query["queries"], query["origins"])
                        reading.validate(records, review)
                        state.update(sources=records, review_sources=review)
                    else:
                        table = data.search(query["dataset_queries"])
                        data.validate(table)
                        state["dataset"] = table
                except ValueError as exc:
                    response = {"error": str(exc)[:500] or "자료를 확보하지 못했습니다."}
        advance(state, response)
        if exhausted(state):
            stop_for_budget(state)
    save(project, state)


def execute(project, args):
    verify = args.command == "verify"
    if not verify and not (args.allow_codex and args.allow_search):
        raise ValueError("질문·공개 근거·생성 자료의 Codex 전송과 OpenAlex·Crossref 검색에 동의할 때만 "
                         "--allow-codex --allow-search를 사용하세요. " + FULL_TEXT_NOTICE +
                         " UCI·Zenodo 검색과 Codex에 자료 설명·표본 전송은 --allow-data로 선택하세요. "
                         "질문에서 민감한 정보는 빼세요.")
    question = research.read_project(project / "research.json")["question"]
    exists = (project / STATE).exists()
    if args.command == "start" or (args.command == "run" and not exists):
        if exists:
            raise ValueError("기존 scholar.json을 덮어쓰지 않습니다. run으로 재개하거나 verify로 검산하세요.")
        if not args.allow_full_text:
            raise ValueError(FULL_TEXT_NOTICE)
        check_files(project, {})
        state = {**initial(question, allow_data=args.allow_data), "started_at": datetime.now(timezone.utc).isoformat(),
                 "python": sys.version.split()[0], "platform": sys.platform}
        save(project, state, new=True)
    else:
        state, recovered = load(project, question, args)
        if recovered and state["status"] != "running":
            return {"status": state["status"], "step_count": len(state["steps"]), "file": str(project / STATE)}
    if args.command in ("run", "step"):
        while True:
            one_step(project, state)
            if args.command == "step" or state["status"] != "running":
                break
    result = {"status": state["status"], "step_count": len(state["steps"]), "file": str(project / STATE)}
    if verify:
        result["verified"] = True
    return result


class Parser(argparse.ArgumentParser):
    def error(self, message):
        self.exit(2, json.dumps({"error": message}) + "\n")


def main(argv=None):
    parser = Parser(description=__doc__, allow_abbrev=False)
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("start", "step", "run", "verify"):
        cmd = commands.add_parser(name, allow_abbrev=False)
        cmd.add_argument("project", type=Path)
        if name != "verify":
            cmd.add_argument("--allow-codex", action="store_true", help="Share this question and study outputs with Codex")
            cmd.add_argument("--allow-search", action="store_true", help="Send search terms to OpenAlex and Crossref")
            cmd.add_argument("--allow-full-text", action="store_true",
                             help="Share complete licensed PMC/arXiv bodies with Codex for design and review "
                                  "(up to two papers, 280,000 characters total). Drafts and revisions use cited passages.")
            cmd.add_argument("--allow-data", action="store_true", help="Search UCI and Zenodo and share a small preview with Codex")
    args = parser.parse_args(argv)
    project = args.project.absolute()
    try:
        for filename in ("research.json", STATE, "scholar"):
            ensure_unlinked(project / filename)
        with (project / "research.json").open("rb") as guard:
            lock_project(guard)
            result = execute(project, args)
    except (OSError, ValueError, KeyError, IndexError, TypeError, ArithmeticError, RecursionError) as exc:
        sys.stderr.write(json.dumps({"error": str(exc)}) + "\n")
        return 2
    print(json.dumps(result))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
