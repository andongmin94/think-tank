"""One explicit, finite experimental choice. The model cannot provide executable input.

The local experiment supplies the candidates and the quantities it can measure.
No project text, paths, or reference answers belong in the observation.
"""

import json
import os
from pathlib import Path
import subprocess
import tempfile

from _agent_cli import FLAGS, check_login, prepare_agent

DIRECTIONS = ("lower", "within", "higher")
RULES = """Select exactly one of the supplied follow-up experiments using the measurements.
Use only this numeric record. Do not use other tools, files, commands, web, or prior answers.
Choose a candidate ID, one observable, and predict how its final reported value will change
from the latest pilot value. Use within for an absolute difference no larger than the supplied
tolerance. Give one concise scientific justification in plain Korean, at most 160 characters.
Do not state a reference answer, claim convergence, give code, include personal data, or use Markdown."""


def schema(candidates, observables):
    fields = {"choice": {"type": "string", "enum": list(candidates)},
              "quantity": {"type": "string", "enum": list(observables)},
              "direction": {"type": "string", "enum": list(DIRECTIONS)},
              "reason": {"type": "string"}}
    return {"type": "object", "properties": fields, "required": list(fields), "additionalProperties": False}


def validate(answer, candidates, observables):
    if (not isinstance(answer, dict) or set(answer) != {"choice", "quantity", "direction", "reason"}
            or not isinstance(answer["choice"], str) or answer["choice"] not in candidates
            or not isinstance(answer["quantity"], str) or answer["quantity"] not in observables
            or answer["direction"] not in DIRECTIONS):
        raise ValueError("허용된 계산 조건과 예측 항목에서만 선택할 수 있습니다.")
    reason = answer["reason"]
    if not isinstance(reason, str) or not reason.strip() or len(reason) > 240 or not reason.isprintable() or "@" in reason:
        raise ValueError("계산 선택 사유는 개인정보 없이 짧은 한 줄로 작성해야 합니다.")
    return answer


def _usage(events):
    for line in events.splitlines():
        event = json.loads(line)
        if event.get("type") == "turn.completed":
            usage = event.get("usage") or {}
            return {key: usage[key] for key in ("input_tokens", "cached_input_tokens", "output_tokens")
                    if type(usage.get(key)) is int and usage[key] >= 0}
    return {}


def ask(task, observation, candidates, observables, project):
    """One signed-in Codex request, no retry. Only the structured answer and token counts are retained."""
    cli = prepare_agent("codex", project=project)
    prompt = "\n".join((RULES, task, json.dumps({"observations": observation, "choices": candidates},
                                              ensure_ascii=False, allow_nan=False)))
    env = {k: v for k, v in os.environ.items()
           if k.upper() not in {"CODEX_API_KEY", "OPENAI_API_KEY", "OPENAI_BASE_URL", "OPENAI_API_BASE"}}
    with tempfile.TemporaryDirectory(prefix="think-tank-choice-") as scratch:
        work = Path(scratch)
        output = work / "choice.json"
        spec = work / "schema.json"
        spec.write_text(json.dumps(schema(candidates, observables)), encoding="utf-8")
        options = dict(cwd=work, env=env, creationflags=FLAGS)
        check_login(cli["path"], **options)
        cmd = [cli["path"], "exec", "--ephemeral", "--ignore-user-config", "--no-subagents",
               "--sandbox", "read-only", "--skip-git-repo-check", "--json", "--color", "never",
               "-c", 'web_search="disabled"', "-c", "project_doc_max_bytes=0",
               "-c", "memories.use_memories=false", "-c", "memories.generate_memories=false"]
        for feature in ("shell_tool", "apps", "plugins", "browser_use", "image_generation", "hooks"):
            cmd.extend(("--disable", feature))
        cmd.extend(("--output-schema", str(spec), "--output-last-message", str(output), "-"))
        try:
            result = subprocess.run(cmd, input=prompt.encode("utf-8"), capture_output=True, timeout=240, **options)
        except (subprocess.TimeoutExpired, OSError) as exc:
            raise ValueError("Codex 요청을 마치지 못했습니다. 자동 재시도는 하지 않습니다.") from exc
        if result.returncode or not output.is_file() or output.stat().st_size > 8192:
            raise ValueError("Codex 응답을 받지 못했습니다. 로그인과 연결, 사용 한도를 확인하세요. 자동 재시도는 하지 않습니다.")
        try:
            answer = json.loads(output.read_text(encoding="utf-8-sig"))
            tokens = _usage(result.stdout)
        except (ValueError, RecursionError, AttributeError) as exc:
            raise ValueError("Codex 응답 형식이 올바르지 않습니다.") from exc
        return validate(answer, candidates, observables), {"cli_version": cli["version"], "usage": tokens}
