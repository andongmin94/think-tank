"""Plan, advance, resume or verify a bounded local numerical study."""

import argparse
from contextlib import contextmanager
import csv
from datetime import datetime, timezone
import hashlib
import html
import json
import math
import os
from pathlib import Path
import re
import sys
import tempfile

from _publication_files import digest_file, ensure_unlinked
import _research_models as models
import research

STATE = "autonomy.json"
REPORT = "research-report.md"
MODES = ("auto", "mixing", "integral", "csv", "codex")
END_STATES = ("completed", "inconclusive", "budget_exhausted")


# Exact prior file versions in 7963787. Only CLI discovery and the choice of AI changed for replay.
PRE_AGENT_FILES = {
    "autoresearch.py": "3dc14e4eb2cef0371947210c97d1a49d8fedfdd745c8f1b8cf98ffd212192bf7",
    "_codex_study.py": "1f74ccb45e7903581ab4481592fdb6f01e213e6cdcb3c51d60f1ee05f3b0cd87",
}
# The same files in 485b8ec through 362bbc3, before Claude Code studies.
PRE_CLAUDE_FILES = {
    "autoresearch.py": "bc72ccf2b28d2bd5c68e2a49c5f39b29abfd2812e4cc094cae56913e7090006c",
    "_codex_study.py": "fc582181e9a634e9860f8ce197e6b2b2064d230cf783e9da6c48a9bb3f56fbfc",
    "_agent_cli.py": "20315bcb1ab52912ada44aa1f2c6c6a50dc324ddbe0fcab5d4a12dc5be319399",
}
# 3afe23a, whose Claude Code reports still showed the mode name in the summary line.
PRE_LABEL_FILES = {"autoresearch.py": "891382342c926f07cf6cfc8d126d0890b000c809652f4d324c5899510def8ddb"}


def pin_agent_files(hashes, previous):
    if isinstance(previous, dict) and previous.get("autoresearch.py") == PRE_AGENT_FILES["autoresearch.py"]:
        hashes.update({name: value for name, value in PRE_AGENT_FILES.items() if name in hashes})
        return True
    if "_codex_study.py" in hashes:
        hashes["_agent_cli.py"] = digest_file(Path(__file__).with_name("_agent_cli.py"))
    for files in (PRE_CLAUDE_FILES, PRE_LABEL_FILES):
        if isinstance(previous, dict) and previous.get("autoresearch.py") == files["autoresearch.py"]:
            hashes.update({name: value for name, value in files.items() if name in hashes})
    return False


def digest(value: dict) -> str:
    data = json.dumps(value, allow_nan=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(data.encode("ascii")).hexdigest()


def choose_mode(mode: str, question: str, source: Path | None) -> str:
    if source is not None:
        if mode not in ("auto", "csv") or not source.is_absolute():
            raise ValueError("--input은 CSV 분석에만 사용합니다. size,value 파일의 절대 경로를 지정하세요.")
        return "csv"
    if mode == "csv":
        raise ValueError("CSV 분석에는 --input으로 기존 size,value 파일의 절대 경로를 지정하세요.")
    if mode != "auto":
        return mode
    if (re.search(r"두\s*준위|이준위|two[- ]level", question, re.I)
            and re.search(r"혼합\s*각|mixing\s*angle", question, re.I)):
        return "mixing"
    import _quadrature
    if _quadrature.matches(question):
        return "integral"
    raise ValueError("이 질문에 맞는 자동 계산을 정할 수 없습니다. 두 준위 혼합각 연구라면 --mode mixing, "
                     "적분이라면 'integrate sin(x) from 0 to pi'처럼 수식과 구간을 적은 질문, "
                     "관측 자료가 있다면 --input과 CSV의 절대 경로를 사용하세요.")


@contextmanager
def reserve_codex(project, state, persist):
    """An interrupted request counts. Only a known failure before exec is refundable."""
    from _agent_cli import AgentUnavailable
    state["codex_requests"] += 1
    persist(project, state)
    try:
        yield
    except AgentUnavailable:
        state["codex_requests"] -= 1
        persist(project, state)
        raise


def chosen_agent(args) -> str | None:
    """The AI authorized for this command. Consent is never read from a study file."""
    codex, claude = getattr(args, "allow_codex", False), getattr(args, "allow_claude", False)
    if codex and claude:
        raise ValueError("--allow-codex와 --allow-claude 중 하나만 사용하세요. 한 연구에는 한 가지 AI만 씁니다.")
    return "claude" if claude else "codex" if codex else None


def recorded_agent(state: dict) -> str:
    """Only Claude Code studies record the field. Its absence means Codex."""
    if state.get("agent", "claude") != "claude":
        raise ValueError("연구 기록의 agent 값이 올바르지 않습니다.")
    return "claude" if "agent" in state else "codex"


def agent_field(agent: str) -> dict:
    """Codex stays implicit in study files and in calls to the model functions."""
    return {"agent": agent} if agent == "claude" else {}


def require_agent(agent: str | None, state: dict | None = None) -> None:
    recorded = recorded_agent(state) if state else None
    if recorded and agent and agent != recorded:
        from _agent_cli import NAMES
        raise ValueError(f"{NAMES[recorded]}로 시작한 연구입니다. 다른 AI로 바꿀 수 없습니다. "
                         f"--allow-{agent} 대신 --allow-{recorded}를 사용하세요.")
    if not agent:
        option = f"--allow-{recorded}를" if recorded else "--allow-codex 또는 --allow-claude를"
        raise ValueError("AI 연구에는 질문과 연구 설계·계산 요약 전송에 대한 명시적 동의가 필요합니다. "
                         f"허용한 경우에만 이 명령에 {option} 추가하세요.")


def design(project: Path, mode: str, source: Path | None, limit: int, atol: float, *,
           existing: dict | None = None, agent: str | None = None) -> dict:
    if type(limit) is not int or not 1 <= limit <= 64:
        raise ValueError("--max-steps는 1부터 64까지의 정수여야 합니다.")
    if type(atol) not in (float, int) or not math.isfinite(atol) or atol <= 0:
        raise ValueError("--atol은 양의 유한한 값이어야 합니다.")
    manual = research.read_project(project / "research.json")
    question = manual["question"]
    mode = choose_mode(mode, question, source)
    files = ["autoresearch.py", "research.py", "_publication_files.py"]
    metadata, extra = None, {}
    if mode == "codex":
        limit = min(limit, 3)
        recorded = None
        if existing is None:
            require_agent(agent)
        else:
            agent = recorded_agent(existing)
            recorded = existing.get("parameters")
            if not isinstance(recorded, dict) or not recorded:
                raise ValueError("저장된 AI 계획이 없습니다. 새 요청으로 대체할 수 없습니다.")
        import _codex_study
        plan = _codex_study.plan(question, atol, limit, recorded=recorded, **agent_field(agent))
        extra = agent_field(agent)
        files.extend(["_codex_study.py", "_quadrature.py"])
    elif mode == "integral":
        import _quadrature
        plan = _quadrature.plan(question, atol)
        files.append("_quadrature.py")
    elif mode == "mixing":
        plan = models.mixing_plan(atol)
        files.extend(["_research_models.py", "mixing_angle.py"])
    elif mode == "csv":
        if source.drive.startswith("\\\\"):
            raise ValueError("로컬 CSV 파일을 선택하세요.")
        points, metadata = research.read_csv(source)
        plan = models.csv_plan(points, atol)
        files.append("_research_models.py")
    else:
        raise ValueError("알 수 없는 실험입니다.")
    # Manual observations may be appended independently of this study.
    inputs = {k: manual.get(k) for k in ("question", "hypothesis", "alternative", "plan", "stop_when")}
    hashes = {name: digest_file(Path(__file__).with_name(name)) for name in files}
    pin_agent_files(hashes, existing.get("code_sha256") if existing else None)
    return {"schema_version": 1, "mode": mode, "question": question, "design_sha256": digest(inputs),
            "input": metadata, "max_steps": limit, "atol": atol,
            "code_sha256": hashes, **extra, **plan}


def advance(state: dict, *, agent: str | None = None, recorded: dict | None = None) -> None:
    if state["status"] != "running" or len(state["steps"]) >= state["max_steps"]:
        raise ValueError("이미 종료된 연구입니다. verify로 결과를 검산하세요.")
    mode = state["mode"]
    args = state["parameters"], state["steps"], state["atol"]
    if mode == "codex":
        if recorded is None:
            require_agent(agent, state)
        elif not isinstance(recorded, dict) or not isinstance(recorded.get("review"), dict):
            raise ValueError("저장된 AI 검토 기록이 없습니다.")
        import _codex_study
        result = _codex_study.step(*args, recorded=recorded, **agent_field(recorded_agent(state)))
        if not isinstance(result["step"].get("review"), dict):
            raise ValueError("실험 결과에 AI 검토 기록이 없습니다.")
    elif mode == "integral":
        import _quadrature
        result = _quadrature.step(*args)
    elif mode == "mixing":
        result = models.mixing_step(*args)
    else:
        result = models.csv_step(*args)
    step, status, conclusion = result["step"], result["status"], result["conclusion"]
    if (step["index"] != len(state["steps"]) + 1 or status not in ("running", *END_STATES)
            or not all(isinstance(step[k], str) and step[k].strip()
                       for k in ("action", "observation", "reason", "next_step"))
            or not isinstance(step["points"], list)
            or not all(research.valid_point(p["size"], p["value"]) for p in step["points"])):
        raise ValueError("실험 결과의 단계 번호, 측정값 또는 판단 기록을 확인하세요.")
    if status == "running" and step["index"] == state["max_steps"]:
        status = "budget_exhausted"
        conclusion = f"{step['index']}단계 예산을 모두 사용해 결론을 유보한다. 마지막 관찰은 다음과 같다. {step['observation']}"
        step["next_step"] = f"예산 소진으로 종료했다. 실행하지 않은 후속 실험은 다음과 같다. {step['next_step']}"
    state["steps"].append(step)
    state.update(status=status, conclusion=conclusion)


def review_budget_used(state: dict) -> bool:
    return state["mode"] == "codex" and state["codex_requests"] == 4 and state["status"] == "running"


def agent_name(state: dict) -> str:
    from _agent_cli import NAMES
    return NAMES[recorded_agent(state)]


def stop_reviews(state: dict) -> None:
    state.update(status="budget_exhausted", conclusion=f"중단된 시도를 포함해 {agent_name(state)} 요청 예산을 모두 사용했다. "
                 "저장된 관측만으로 결론을 유보한다.")


def report(state: dict) -> bytes:
    """Render solely from the checkpoint, including the exact replay conditions."""
    steps = state["steps"]
    codex = state["mode"] == "codex"
    name = agent_name(state) if codex else ""
    title = state["mode"]
    if "agent" in state and state["code_sha256"]["autoresearch.py"] != PRE_LABEL_FILES["autoresearch.py"]:
        title = f"{name} 자율 연구"

    def prose(text):
        # Keep generated text from inserting active Markdown or HTML in the report.
        if not codex:
            return text
        return re.sub(r"([\\\[\]*_])", r"\\\1", html.escape(" ".join(text.split()), quote=False))

    cost = f"실행한 실험 {len(steps)}개 / 최대 {state['max_steps']}개"
    if codex:
        cost += f", {name} 요청 예산 배정 {state['codex_requests']}/4회(중단된 시도 포함)"
    if state["mode"] == "csv":
        cost += f", 관측값 {len(state['parameters']['points'])}개, 모형 적합 {sum(s.get('fits', 0) for s in steps)}회"
    elif steps and all("evaluations" in s for s in steps):
        cost += f", 함수 평가 {sum(s['evaluations'] for s in steps):,}회"
    lines = ["# 수치 연구 보고서", "", "    " + "\n    ".join(state["question"].splitlines()), "",
             f"**{title} · {state['status']}**  ", cost + f", 절대 허용치 {state['atol']}", "",
             prose(state["conclusion"]), "", f"## {name}가 제안한 가설과 실험 설계" if codex else "## 가설과 실험 설계", "",
             f"- **가설** {prose(state['hypothesis'])}", f"- **경쟁 가설** {prose(state['alternative'])}",
             f"- **방법** {prose(state['plan'])}", f"- **종료 조건** {prose(state['stop_when'])}", "", "## 관측과 판단", ""]
    for step in steps:
        label = f"{name}의 해석" if codex else "판단 근거"
        observation = ("**로컬 계산 결과** " if codex else "") + step["observation"]
        reason = step["reason"].removeprefix(f"{name} 해석 · ")
        lines.extend([f"### {step['index']}. {prose(step['action'])}", "", observation, "",
                      f"- **{label}** {prose(reason)}", f"- **다음 조치** {prose(step['next_step'])}", ""])
    lines.extend(["## 해석의 한계", "", prose(state["limitations"]), "", "## 검산과 재실행", "",
                  f"{state['started_at']} · Python {state['python']} · {state['platform']}", "",
                  "같은 버전의 Think Tank 루트에서 PROJECT를 연구 폴더로 바꿔 실행한다.", ""])
    if codex:
        lines.extend([f"저장된 {name} 선택을 사용해 로컬 수치 결과를 다시 계산한다. 모델을 다시 호출하지 않으며 "
                      "모델의 해석이 과학적으로 타당한지는 별도로 판단해야 한다.", ""])
    else:
        lines.extend(["별도로 반복하려면 NEW에 새 경로를, QUESTION에 위 질문을 입력한다.", ""])
    source = state["input"]
    if source:
        lines.extend(["CSV에는 아래 파일의 절대 경로를 넣는다.", "",
                      "    " + "\n    ".join(source["path"].splitlines()), f"    SHA-256 {source['sha256']}", ""])
    options = f"--mode {state['mode']} --max-steps {state['max_steps']} --atol {state['atol']}"
    if source:
        options += ' --input "CSV"'
    lines.extend(["~~~sh", 'python scripts/autoresearch.py verify "PROJECT"'])
    if not codex:
        lines.extend(["", 'python scripts/research.py init "NEW" --question "QUESTION"',
                      f'python scripts/autoresearch.py run "NEW" {options}'])
    lines.extend(["~~~", "", "### 코드 SHA-256", ""])
    lines.extend(f"- {name} `{sha}`" for name, sha in sorted(state["code_sha256"].items()))
    return ("\n".join(lines) + "\n").encode("utf-8")


def write_atomic(path: Path, data: bytes, *, new: bool) -> None:
    # The project lock serializes writers. A killed process leaves the last complete JSON readable.
    stream = tempfile.NamedTemporaryFile(dir=path.parent, prefix=".study-", delete=False)
    temporary = Path(stream.name)
    try:
        with stream:
            stream.write(data)
        if new and path.exists():
            raise FileExistsError(f"기존 파일을 덮어쓸 수 없습니다. {path.name}")
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


def save(project: Path, state: dict, *, new: bool = False) -> None:
    if (project / REPORT).exists():
        raise FileExistsError(f"기존 {REPORT}를 덮어쓸 수 없습니다.")
    output = None
    if state["status"] in END_STATES:
        output = report(state)
        state["report_sha256"] = hashlib.sha256(output).hexdigest()
    data = research.serialize({**state, "state_sha256": digest(state)}).encode("utf-8")
    write_atomic(project / STATE, data, new=new)
    if output is not None:
        write_atomic(project / REPORT, output, new=True)


def load(project: Path, *, verify_only: bool, agent: str | None) -> dict:
    state = json.loads((project / STATE).read_text(encoding="utf-8"))
    if not isinstance(state, dict) or state.pop("state_sha256", None) != digest(state):
        raise ValueError("autonomy.json이 변경되었거나 손상되었습니다.")
    if "agent" in state and state["mode"] != "codex":
        raise ValueError("AI를 쓰지 않은 연구 기록에 agent 값이 있습니다.")
    if state["mode"] == "codex" and not verify_only:
        require_agent(agent, state)
    source = Path(state["input"]["path"]) if state["input"] else None
    original = design(project, state["mode"], source, state["max_steps"], state["atol"], existing=state)
    for key, value in original.items():
        if state.get(key) != value:
            raise ValueError(f"연구 설계, 코드 또는 입력이 달라졌습니다. {key} 항목을 확인하세요.")
    if not isinstance(state["steps"], list) or len(state["steps"]) > state["max_steps"]:
        raise ValueError("실험 기록이 예산과 맞지 않습니다.")
    if state["mode"] == "codex":
        count = state.get("codex_requests")
        if type(count) is not int or not 1 + len(state["steps"]) <= count <= 4:
            raise ValueError("저장된 AI 요청 횟수가 실험 기록과 맞지 않습니다.")
    return state


def verify(project: Path, state: dict) -> None:
    replay = {**state, "steps": [], "status": "running", "conclusion": ""}
    for saved in state["steps"]:
        advance(replay, recorded=saved)
        if replay["steps"][-1] != saved:
            raise ValueError(f"재계산한 {len(replay['steps'])}단계가 기록과 다릅니다.")
    if review_budget_used(replay) and state["status"] == "budget_exhausted":
        stop_reviews(replay)
    if (replay["status"], replay["conclusion"]) != (state["status"], state["conclusion"]):
        raise ValueError("재계산한 종료 상태 또는 결론이 기록과 다릅니다.")
    path = project / REPORT
    if state["status"] == "running":
        if path.exists():
            raise ValueError("진행 중인 프로젝트에 최종 보고서가 있습니다.")
    else:
        data = path.read_bytes()
        if report(state) != data or hashlib.sha256(data).hexdigest() != state["report_sha256"]:
            raise ValueError("보고서가 재계산한 결과와 다릅니다.")


def execute(project: Path, args: argparse.Namespace) -> dict:
    exists = (project / STATE).exists()
    command = args.command
    agent = chosen_agent(args)
    if command == "start" or (command == "run" and not exists):
        if exists or (project / REPORT).exists():
            raise FileExistsError("이미 자율 연구 기록이 있습니다. 진행 중이면 run, 검산하려면 verify를 사용하세요.")
        plan = design(project, args.mode or "auto", args.input, 16 if args.max_steps is None else args.max_steps,
                      1e-5 if args.atol is None else args.atol, agent=agent)
        state = {**plan, "started_at": datetime.now(timezone.utc).isoformat(), "python": sys.version.split()[0],
                 "platform": sys.platform, "status": "running", "steps": [], "conclusion": ""}
        if plan["mode"] == "codex":
            state["codex_requests"] = 1
        save(project, state, new=True)
    else:
        if not exists:
            raise ValueError("먼저 start 또는 run으로 연구 계획을 만드세요.")
        if command == "run" and any(x is not None for x in (args.mode, args.input, args.max_steps, args.atol)):
            raise ValueError("진행 중인 설계는 바꿀 수 없습니다. 모드·입력·예산을 다시 지정하지 말고 run PROJECT로 재개하세요.")
        state = load(project, verify_only=command == "verify", agent=agent)
    if command == "verify":
        verify(project, state)
    elif command == "run" and state["status"] in END_STATES and not (project / REPORT).exists():
        # A stop between committing the terminal checkpoint and publishing the report.
        data = report(state)
        if hashlib.sha256(data).hexdigest() != state["report_sha256"]:
            raise ValueError("저장된 해시와 보고서가 일치하지 않습니다.")
        write_atomic(project / REPORT, data, new=True)
    elif command in ("run", "step"):
        while True:
            if state["mode"] == "codex" and state["status"] == "running":
                if review_budget_used(state):
                    stop_reviews(state)
                else:
                    with reserve_codex(project, state, save):
                        advance(state, agent=agent)
                    if review_budget_used(state):
                        stop_reviews(state)
            else:
                advance(state)
            save(project, state)
            if command == "step" or state["status"] != "running":
                break
    return {"status": state["status"], "mode": state["mode"], "step_count": len(state["steps"]),
            "file": str(project / STATE), "verified": command == "verify"}


def lock_project(stream) -> None:
    # Both OS locks are released on process exit, including an interrupted CLI run.
    try:
        if os.name == "nt":
            import msvcrt
            # Lock well past EOF so a buffered read of the last block cannot overlap it.
            stream.seek(1 << 30, os.SEEK_END)
            msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError as exc:
        raise ValueError("이 프로젝트에서 다른 연구 명령이 실행 중입니다.") from exc


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    for name, help_text in (("start", "Save a plan"), ("step", "Commit one experiment"),
                            ("run", "Start or resume to a terminal decision"), ("verify", "Replay without writing")):
        cmd = commands.add_parser(name, help=help_text, allow_abbrev=False)
        cmd.add_argument("project", type=Path)
        if name != "verify":
            cmd.add_argument("--allow-codex", action="store_true",
                             help="Prepare Codex CLI if missing and allow sharing the question and experiment summaries with Codex")
            cmd.add_argument("--allow-claude", action="store_true",
                             help="Use Claude Code with a claude.ai subscription instead of Codex under the same consent")
        if name in ("start", "run"):
            cmd.add_argument("--mode", choices=MODES)
            cmd.add_argument("--input", type=Path, help="Absolute path to an existing UTF-8 size,value CSV")
            cmd.add_argument("--max-steps", type=int, help="1 to 64, default 16")
            cmd.add_argument("--atol", type=float, help="Absolute tolerance, default 1e-5")
    args = parser.parse_args(argv)
    project = args.project.absolute()
    try:
        for name in ("research.json", STATE, REPORT):
            ensure_unlinked(project / name)
        with (project / "research.json").open("rb") as guard:
            lock_project(guard)
            result = execute(project, args)
    except (OSError, ValueError, TypeError, KeyError, IndexError, ArithmeticError, csv.Error, ImportError) as exc:
        sys.stderr.write(json.dumps({"error": str(exc)}, ensure_ascii=False) + "\n")
        return 2
    print(json.dumps(result))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
