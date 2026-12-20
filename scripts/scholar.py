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
import _scholar_evidence as evidence
import _scholar_model as model
import _scholar_runtime as runtime
import _scholar_sources as sources

STATE = "scholar.json"
ARTIFACTS = ("experiment.py", "replicate.py", "results.json", "references.bib", "paper.md")
SCRIPTS = ("scholar.py", "_scholar_evidence.py", "_scholar_model.py", "_scholar_runtime.py",
           "_scholar_sources.py", "research.py", "autoresearch.py", "_publication_files.py",
           "_research_models.py", "_codex_study.py", "_quadrature.py")
PHASE = {"query": "공개 문헌 검색어 설계", "search": "공개 학술 문헌 검색", "design": "근거 대조와 실험 설계",
         "experiment": "실험 코드 작성", "replicate": "독립 검산 코드 작성", "check": "제한 실행과 지표 검증",
         "draft": "근거 기반 원고 작성", "review": "근거와 초안 검토", "revise": "원고 교정과 인용 확인",
         "completed": "논문 초안 완성", "inconclusive": "판단 유보", "budget_exhausted": "요청 한도 도달"}


def initial(question):
    if len(question) > 2000:
        raise ValueError("연구 질문을 2,000자 이내로 줄여 주세요.")
    return {"schema_version": 1, "question": question, "status": "running", "phase": PHASE["query"],
            "next": "query", "codex_requests": 0, "max_requests": 10, "search_requests": 0,
            "steps": [], "sources": [], "conclusion": "",
            "code_sha256": {name: digest_file(Path(__file__).with_name(name)) for name in SCRIPTS}}


def latest(state, key):
    return next((s["response"] for s in reversed(state["steps"]) if s["key"] == key), None)


def context(state):
    """Build each request from an allowlist. The verifier never sees the other program or its values."""
    key = state["next"]
    payload = {"question": state["question"]}
    if key == "query":
        return payload
    payload["papers"] = [{field: p[field] for field in (
        "id", "title", "abstract", "year", "authors", "venue", "doi", "url", "provider")} for p in state["sources"]]
    design = latest(state, "design")
    if key in ("design", "experiment", "replicate"):
        payload.update(language=runtime.GUIDE, tolerance=evidence.TOLERANCE)
        if key == "design":
            if design:
                payload.update(previous_design=design, error=evidence.check_design(design, state["sources"]))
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


def finish(state, status, reason):
    state.update(status=status, next=None, phase=PHASE[status], conclusion=reason)


def advance(state, response=None):
    """One deterministic transition. No external requests, even during replay."""
    key = state["next"]
    if key in model.SCHEMAS:
        model.validate(key, response)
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
    elif key == "search":
        records = state["sources"]
        sources.validate(records)
        count = sum(bool(p["abstract"]) for p in records)
        summary, following = f"문헌 {len(records)}건을 보존했습니다. 초록 {count}건, 서지만 {len(records)-count}건입니다.", "design"
    elif key == "design":
        issue = evidence.check_design(response, state["sources"])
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
                                  latest(state, "experiment"), latest(state, "replicate"))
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
            or (key == "search" and state["search_requests"] >= 2))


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
    files["results.json"] = research.serialize(result)
    if result["verified"]:
        for key in ("experiment", "replicate"):
            files[key + ".py"] = latest(state, key)["code"]
    if state["status"] == "completed":
        paper, refs = evidence.render(state["question"], state["sources"], plan, checks[-1],
                                      latest(state, "revise"), latest(state, "query")["queries"])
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
        advance(base, saved["response"] if key in model.SCHEMAS else None)
        if base["steps"][-1] != saved:
            raise ValueError(f"{saved['index']}단계 재계산 결과가 일치하지 않습니다.")
    for key in ("codex_requests", "search_requests", "started_at", "python", "platform", "artifacts"):
        base[key] = state[key]
    if exhausted(base) and state["status"] == "budget_exhausted":
        stop_for_budget(base)
    if digest(base) != digest(state):
        raise ValueError("저장된 판단이나 결론이 재검산 결과와 다릅니다.")


def load(project, base, *, verify):
    state = json.loads((project / STATE).read_text(encoding="utf-8"))
    if not isinstance(state, dict) or state.pop("state_sha256", None) != digest(state):
        raise ValueError("scholar.json이 손상되었거나 변경되었습니다.")
    for key in ("schema_version", "question", "code_sha256", "max_requests"):
        if state[key] != base[key]:
            raise ValueError(f"연구 질문, 도구 버전 또는 예산이 변경되었습니다. {key}")
    calls = sum(s["key"] in model.SCHEMAS for s in state["steps"])
    if not (calls <= state["codex_requests"] <= 10 and bool(state["sources"]) <= state["search_requests"] <= 2):
        raise ValueError("요청 기록과 예산이 일치하지 않습니다.")
    if state["sources"]:
        sources.validate(state["sources"])
    if verify:
        if "pending" in state:
            raise ValueError("산출물 기록이 중단되었습니다. run으로 재개한 뒤 검산하세요.")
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
        elif key == "search":
            state["search_requests"] += 1
            save(project, state)
            state["sources"] = sources.search(latest(state, "query")["queries"])
        advance(state, response)
        if exhausted(state):
            stop_for_budget(state)
    save(project, state)


def execute(project, args):
    verify = args.command == "verify"
    if not verify and not (args.allow_codex and args.allow_search):
        raise ValueError("질문과 공개 근거·생성 자료의 Codex 전송 및 공개 검색어 전송에 동의할 때만 "
                         "--allow-codex --allow-search를 함께 사용하세요. 민감한 정보는 질문에서 제외하세요.")
    question = research.read_project(project / "research.json")["question"]
    base = initial(question)
    exists = (project / STATE).exists()
    if args.command == "start" or (args.command == "run" and not exists):
        if exists:
            raise ValueError("기존 scholar.json을 덮어쓰지 않습니다. run으로 재개하거나 verify로 검산하세요.")
        check_files(project, {})
        state = {**base, "started_at": datetime.now(timezone.utc).isoformat(),
                 "python": sys.version.split()[0], "platform": sys.platform}
        save(project, state, new=True)
    else:
        state, recovered = load(project, base, verify=verify)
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
            cmd.add_argument("--allow-search", action="store_true", help="Send derived search terms to public indexes")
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
