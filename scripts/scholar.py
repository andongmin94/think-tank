"""Question-led literature search, independent experiments and paper drafting."""

import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
import sys

from _publication_files import digest_file, ensure_unlinked
from autoresearch import (agent_field, agent_name, chosen_agent, digest, lock_project, pin_agent_files,
                          recorded_agent, require_agent, reserve_codex, write_atomic)
import research
import _scholar_data as data
import _scholar_ddp as ddp
import _scholar_evidence as evidence
import _scholar_math as formulas
import _scholar_reading as reading
import _scholar_model as model
import _scholar_python as pyexp
import _scholar_runtime as runtime
import _scholar_sources as sources

STATE = "scholar.json"
ARTIFACTS = ("experiment.py", "replicate.py", "results.json", "references.bib", "paper.md")
SCRIPTS = ("scholar.py", "_scholar_evidence.py", "_scholar_model.py", "_scholar_runtime.py",
           "_scholar_sources.py", "research.py", "autoresearch.py", "_publication_files.py",
           "_research_models.py", "_codex_study.py", "_quadrature.py")
DEEP_SCRIPTS = ("_scholar_public.py", "_scholar_reading.py", "_scholar_data.py")
# Studies that recorded this file keep paragraphs and formulas. All others keep their original manuscript rules.
MATH_SCRIPT = "_scholar_math.py"
# d4d638c used the same model protocol before classification follow-ups shared its transport.
PRE_CLASSIFY = "8a31c1d8c141c0aeec3b4e2b02fe466a676a52173f28105fe80efaf9422d8dd9"
PRE_CLASSIFY_MODEL = "5a099ac54f5375f98f28fadc576dbfe1a4fb92f0df45338c6b37472a2cfe20ef"
# ac38971 and earlier checked SQL metrics without a separate confusion-matrix audit.
PRE_MATRIX = "37e4f28f3602bc160bd25f9241dde3d5a8010fd8ddfc582e4f5060d02838242c"
PRE_MATRIX_SQL = "ec6f09cb6e228ea95663f1d4540944116b0a77f2e8fcda025e4d6fd6db48e94c"
# f78e69d recorded only original-title searches already within the index limit.
PRE_LONG_TITLE = "ce8ff2dca7df7a270194b4ad34d8e68d53b66bc03f8c139612c79da947f3e2cd"
PRE_FOCUS = "996b6d2edfce8c74f527470a73846d9a03a347df431da769fb318b6ea30aef18"
PRE_FOCUS_FILES = {
    "_scholar_reading.py": "12628adfd626bbd2ee784da3cfcada07afe5e62086b9e64e295d7e31508eb7f1",
    "_scholar_public.py": "4fcd6b225a22a1bb365913ccc6fd3c8a6c0c9a6ed862723561555f207e2ab7f5",
}
# 3afe23a and 48ae4e4 used the same first-error, symbol-only formula policy.
PRE_CONSTANT_FILES = {
    "scholar.py": "72dbdba21a15145c59563344c1c162e0cde094ccee807afd7edccd49d5c34cf4",
    "_scholar_evidence.py": "e371f7e97daffa6009fe785c4064b5a82ed8cc3eccd8a70d72dc8cb568455128",
    "_scholar_model.py": "a82eb572627a25972ec9e235f0cb710dac52a571972fd10e26da69243a0095e7",
    MATH_SCRIPT: "ea834180d13bd3941ee527b4846f4e29c56198d3d16fb9d2d6c18951b5ae384b",
}
# 291a79b changed formula checks before separate design and manuscript prompts.
PRE_PARAPHRASE_FILES = {
    "scholar.py": "42567b83a8b32813d682761475025c7dfd9a0fc09571c5f4d6a3f6614ea5b60f",
    "_scholar_model.py": PRE_CONSTANT_FILES["_scholar_model.py"],
}
# Canonical SHA-256 of the complete 11-file manifest in Git 6d0d153.
V1_MANIFEST = "dddcf65275e07d02bc60c7011f51588ab39a79b21696f4a1c0e49dda0c71362b"
# Only completed studies from Git d77d6bc used the legacy excerpt policy.
EXCERPT_MANIFEST = "b8bbef9665f1e7c16e3161e5d250be5bb2381081167fb857aab0633e23cf578f"
# Complete-body v2 checkpoints in Git 40314d3 and e526e4a.
V2_MANIFESTS = {"c8a5f6bed55211788dc742510dba2585e1f4a6a5e4c989ad2899fda3947ba450",
                "adc3382ec771ed86579ee40af2310f20f34d7c59b127bece0aac66a4da60a8a2"}
# Exact non-Python v2/v3 sets in 9f4b64a, 48952f2, 49b26ab and b6c9372.
NON_PYTHON_MANIFESTS = {
    2: {"a8050b069ca81b6034d0a89e4cdd31ab3ce99e4779b930bd21716468f3ee388e",
        "3d98931e5b2bddfb3f8c58666a4364c30054141b8a680f13684f0e9c493282d7",
        "2c461d84460b759adac22bce579919cb8666b587b312c6ad3857b4e450a1cda6",
        "e91252fa730a54d6dac4e7bcc02d57cb0f56165b5a70478fb6220291837fdb79"},
    3: {"9b3e7ba7df0ecf37359ab8e49a3361daa9c120cbf6b2457fd0b33bbc7996c267",
        "a15ef77516713a56fc452814f428b1eebd0a7fefc53233817e712d561b6989b5",
        "1df2f24f38ce8995cefa0cc0ea3ac056819a4112574048c06b57688a15dd7071",
        "32b48a45a9a6e4186d24d6e1f786d84df905d513b07b7d575c01cc72eba42a1c"},
}
# The 17-file Python manifest in b6c9372 predates configurable training.
PYTHON_MANIFEST = "70f0111a7aa0fc7a1f222459909f6453cef40d9728e62b3de62c680bcf56c9b1"
PYTHON_SCRIPTS = ("_scholar_python.py", "_scholar_sandbox.py")
DDP_CORE = ("_scholar_ddp.py", "ddp_train.py")
DDP_WORKLOADS = ("_scholar_workload.py", "_scholar_finetune.py")
DDP_SCRIPTS = DDP_CORE + DDP_WORKLOADS
# Exact manifests in 39d4426 for v2, v3, standard Python and extended CUDA.
PRE_DDP_MANIFESTS = {
    14: "fcb9be7d2de07394bc9418eb0b282c3f62c15f256e9102dc9d3aa712b0c18ebf",
    15: "f2955d0c9442d39855baaf376ca9429d8d6174a27833b895ac1d9a957e719388",
    17: "7f54beed4d9f145d6207ce307f965591e1f4cef8bf15a6e43192cce164b96bef",
    18: "9242f4bf075e974513ef7215c398c88b82cd3ddb1a0c96bdf90eca2fc74681fa",
}
# Full manifests in 7a49b24. Its 20-file DDP trainer only accepted numeric inputs.
PRE_WORKLOAD_MANIFESTS = {
    14: "83229b9f46487ea12a075ca0c987b51cf1fa3a61fbb281aba549b7243d2ae424",
    15: "99ddaa8a887edbe93d05834bcf248d134c8c3e53bb1e66f7078d3c94e0229398",
    17: "4eb3e30868c9a8cff18a61e196e32cfcd7e6207b7bbe8f5d90b8ec32dce6de37",
    18: "f166dac6dbee3448f9dff91a792aca910d4b79ed59462e4487380d18dbe1a826",
    20: "220de5dcefaffc0a0133b8cfc083a4303f5d34580ab439e7133508e144d8583d",
}
# Released 988f412, before project workers preferred Python 3.15.
PRE_315_MANIFESTS = {
    14: "e4b47ededa8a709dbc40829b5955a3a435232952b09a37375b800e8d52a0a963",
    15: "4ca012ff3a06aa8ddabe8b780dcdde0ac2291424eccdbc7952713e86227c0448",
    17: "c9c5ed414256c2d7591bfd406a5f382e984d0c7c875ddd6b1e042b879081aec9",
    18: "0ddd190a7c77f602ec1fde90d2a85a93dd16714aac68c9ad91eedd7dd67f2ba9",
    22: "a138d8e303a8b23fdfbecdb7b04ea1f61bef0bb65ab1c8645a38c18263c58683",
}
# a7a4c92 pinned the worker patch before both apps preferred 3.15.3.
PRE_PATCH_MANIFESTS = {
    14: "31bc2a5b0282469c4e3c75528abd7008fcc462408606cc4be42e84d72f60ec77",
    15: "064c10da7432e0edf26e27ec0787dccdd8fd8884fc389011aacbc48b436a9473",
    17: "37ee7ec61e7e26381647018d2e044dd35fed840394aa328c811041b8a572ad30",
    18: "1648c74f7d13cb63546a514779abef3d4abeaf5d126e9115803381341e5d1682",
    22: "1b30674c054843b8d3b4e622c4dac472c8e415e20609e383f8be5ec7b28f2f4b",
}
# Last versions before manuscripts kept paragraphs and accepted formulas.
PRE_MATH_MANIFESTS = {
    # 7963787 in v2, v3, standard Python, extended CUDA and DDP studies.
    "3cbc3af5f1308e88ebc3e0fd5ea35e26232f86811c526fcbbcb7e44c7bc42cee",
    "e4258871c3f9f6006bf4e75f8b680d2ed4d92b3ccfa2098b852206c3cd555fa1",
    "4dc9baef620e03b8d694b8e8a59168f7aa809bc46cfe0862b4537326de902f6d",
    "bd5dd1f87a7ad45195b971f70233e65c4eea037a4609bad634c814befa912b6e",
    "127defb6af2ca726d7602d604ba2e9394466593bd05b55cff69793610582e2c3",
    # 485b8ec through 5d7540e in the same order.
    "68743ee3f9d32c4dadb04e70052aff85ba0ae88a5fb93468296fc862c04b4a1c",
    "5b36b971c58e402cecb51e64e202fb63eaf61224b56982c4f384f2f29f855c9b",
    "9547b7a4e1902f8bdc51d7fa1152be7c4b0d4c09c0c80d060a946023a871d1e4",
    "c5e945205215d0457cfa542d30fe3cad1f1288a02b6333401a244c96f8f84598",
    "c83726e670af84cf5cc3712362c113fe751a8e2970ff09401679ab3f90b682a8",
}
# 0138da3 through 362bbc3 in the same order, before Claude Code studies.
PRE_CLAUDE_MANIFESTS = {
    "cdecaf22f2c3aa57694733b875081b70e4f1d984de4cd9a760db32f09d245929",
    "30ec5a236e28841f15cb2c8f76c2562ea7e3eec787e3b02057b8aba6519044fa",
    "c7b7cac7645b4193edfa47ec2233e258285e5c8f7a983f8e3ef4e4012249a889",
    "dfbcc9206bd4f6fb49707161c21dfe6da3e38169558a65dcee45b176d6549cea",
    "829f7316ea05e30971eb1bb61c76e027c2525dd7e3cd9d91251bdc1fb91100c7",
}
FULL_TEXT_NOTICE = ("새 연구의 --allow-full-text는 Europe PMC·PMC와 arXiv의 공개 본문을 조사하고 "
                    "설계·검토 시 선택한 AI(Codex 또는 Claude Code)에 본문 전체(최대 2편, 절 텍스트 합계 280,000자)를 전송합니다. "
                    "초안 작성·교정에는 채택한 인용과 주변 문맥만 보냅니다.")
BATCH_NOTICE = ("--allow-full-text와 --paper-limit N은 전문 1~50편(각 280,000자, 총 1,400만 자 이내)을 나눠 읽고 "
                "선택한 AI(Codex 또는 Claude Code) 요청을 최대 N+10회 사용합니다. --allow-data는 공개 CSV 최대 2 GiB를 저장하고 "
                "설명과 최대 세 행을 공유합니다. 기본 분석은 로컬 SQLite입니다.")
PHASE = {"read": "논문 본문 검토", "dataset": "공개 데이터 탐색과 검증", "query": "공개 문헌 검색어 설계", "search": "공개 학술 문헌 검색", "design": "근거 대조와 실험 설계",
         "experiment": "실험 코드 작성", "replicate": "독립 검산 코드 작성", "check": "제한 실행과 지표 검증",
         "draft": "근거 기반 원고 작성", "review": "근거와 초안 검토", "revise": "원고 교정과 인용 확인",
         "completed": "논문 초안 완성", "inconclusive": "판단 유보", "budget_exhausted": "요청 한도 도달"}


def initial(question, *, version=2, allow_data=False, legacy=None, paper_limit=None, python_experiment=None,
            training_budget=None, ddp_config=None, agent="codex"):
    if len(question) > 2000:
        raise ValueError("연구 질문을 2,000자 이내로 줄여 주세요.")
    if type(version) is not int or version not in (1, 2, 3) or type(allow_data) is not bool:
        raise ValueError("지원하지 않는 연구 버전 또는 데이터 설정입니다.")
    if python_experiment is not None and (version != 3 or python_experiment not in ("cpu", "cuda", "ddp")):
        raise ValueError("실험 모드는 --paper-limit N과 --python-experiment cpu, cuda 또는 ddp를 함께 선택하세요.")
    if (python_experiment == "ddp") != (ddp_config is not None):
        raise ValueError("DDP 연구에는 명시적인 분산 학습 설정이 필요합니다.")
    if allow_data and ddp_config and "workload" in ddp_config:
        raise ValueError("로컬 DDP 입력과 공개 데이터 검색(--allow-data)을 함께 사용할 수 없습니다.")
    if training_budget is not None and python_experiment != "cuda":
        raise ValueError("확장 학습은 --python-experiment cuda에서만 사용할 수 있습니다.")
    state = {"schema_version": version, "question": question, "status": "running", "phase": PHASE["query"],
             "next": "query", "codex_requests": 0, "max_requests": 10, "search_requests": 0,
             "steps": [], "sources": [], "conclusion": ""}
    state.update(agent_field(agent))
    if version == 1:
        if digest(legacy) != V1_MANIFEST:
            raise ValueError("v1 연구 코드 해시가 기준 버전 6d0d153과 다릅니다.")
        shared = {name: digest_file(Path(__file__).with_name(name)) for name in SCRIPTS[5:]}
        pin_agent_files(shared, legacy)
        for name, value in shared.items():
            if value != legacy[name]:
                raise ValueError(f"v1 연구의 공용 도구가 변경되었습니다. {name}")
        state["code_sha256"] = legacy
    else:
        state.update(allow_data=allow_data, review_sources={}, dataset=None,
                     code_sha256={name: digest_file(Path(__file__).with_name(name))
                                  for name in SCRIPTS + DEEP_SCRIPTS})
        # Only an older scholar.py may lack the file. Its exact manifest is checked by load.
        if legacy is None or MATH_SCRIPT in legacy or legacy["scholar.py"] == state["code_sha256"]["scholar.py"]:
            state["code_sha256"][MATH_SCRIPT] = digest_file(Path(__file__).with_name(MATH_SCRIPT))
        if pin_agent_files(state["code_sha256"], legacy):
            # Restore the exact companion hashes from 7963787 before checking older full manifests.
            state["code_sha256"].update({
                "scholar.py": "1eb1eddbeb04ce0046d3be553d964a641ee908eda8172fac2266768f4dac7a3b",
                "_scholar_model.py": "d54c808c831d1ec5e5f6adc0619c2eed58e115ee7cad3bf5c3bd0623c8f45094",
            })
        if version == 3:
            if type(paper_limit) is not int or not 1 <= paper_limit <= 50:
                raise ValueError(BATCH_NOTICE)
            state.update(paper_limit=paper_limit, max_requests=paper_limit + 10)
            state["code_sha256"]["_scholar_large.py"] = digest_file(Path(__file__).with_name("_scholar_large.py"))
            if python_experiment:
                state["python_experiment"] = python_experiment
                scripts = PYTHON_SCRIPTS
                if ddp_config is not None:
                    state["ddp_config"] = ddp_config
                    scripts += ("_scholar_training.py", *DDP_SCRIPTS)
                elif training_budget is not None:
                    state["training_budget"] = training_budget
                    scripts += ("_scholar_training.py",)
                for name in scripts:
                    state["code_sha256"][name] = digest_file(Path(__file__).with_name(name))
    return state


def latest(state, key):
    return next((s["response"] for s in reversed(state["steps"]) if s["key"] == key), None)


def supports_math(state):
    return MATH_SCRIPT in state.get("code_sha256", ())


def legacy_formulas(state):
    return state["code_sha256"].get(MATH_SCRIPT) == PRE_CONSTANT_FILES[MATH_SCRIPT]


def read_notes(state):
    return [note for step in state["steps"] if step["key"] == "read" for note in step["response"]["notes"]]


def batch_context(state):
    review = state["review_sources"]
    notes = read_notes(state)
    if state["next"] == "read":
        batch = reading.next_batch(review, len(notes))
        ids = {text["source_id"] for text in batch}
        return {"texts": batch, "papers": [{k: p[k] for k in ("id", "title", "year", "doi")}
                                          for p in state["sources"] if p["id"] in ids]}
    # Later stages receive the grounded summaries, never the body collection.
    payload = {}
    if state["next"] in ("design", "draft", "review", "revise"):
        payload["review_sources"] = {"notes": review["notes"], "candidates": review["candidates"],
                                     "links": review["links"][:150],
                                     "reading_notes": [n for n in notes if n["quote"]]}
    if state["dataset"] is not None:
        import _scholar_large as large
        payload["dataset"] = large.context(state["dataset"])
    return payload


def context(state):
    """Build each request from an allowlist. The verifier never sees the other program or its values."""
    key = state["next"]
    payload = {"question": state["question"]}
    batched = state["schema_version"] == 3
    if batched:
        payload["schema_version"] = 3
        payload.update(batch_context(state))
        if key == "read":
            return payload
    elif state["schema_version"] == 2:
        payload["schema_version"] = 2
        if key in ("design", "draft", "review", "revise"):
            review = state["review_sources"]
            if key in ("draft", "revise") and review.get("body_mode") == "complete":
                payload["review_sources"] = reading.context(review, evidence=latest(state, "design")["evidence"])
            else:
                payload["review_sources"] = reading.context(review)
        if state["dataset"] is not None:
            payload["dataset"] = data.context(state["dataset"])
    if workload := state.get("ddp_config", {}).get("workload"):
        # Inputs and hashes remain local. Even the search planner only sees the selected task.
        payload["workload"] = {k: workload[k] for k in ("kind", "finetune") if k in workload}
    if key == "query":
        return payload
    device = state.get("python_experiment")
    if device:
        payload["python_experiment"] = device
        if device == "ddp":
            config = state["ddp_config"]
            payload["ddp"] = {k: config[k] for k in ("device", "backend", "nodes", "workers", "hours")}
            payload["ddp"]["world_size"] = config["nodes"] * config["workers"]
        elif budget := state.get("training_budget"):
            # Share limits and logical device count, never physical IDs or machine details.
            payload["training_limits"] = {"hours_per_implementation": budget["hours"],
                                          "gpu_memory_percent": budget["gpu_memory_percent"],
                                          "gpu_count": len(budget["gpu_ids"])}
    payload["papers"] = [{field: p[field] for field in (
        "id", "title", "abstract", "year", "authors", "venue", "doi", "url", "provider")} for p in state["sources"]]
    if batched:
        read_ids = {n["source_id"] for n in read_notes(state)}
        for paper in payload["papers"]:
            if paper["id"] in read_ids or key != "design":
                paper.pop("abstract")
            paper["authors"] = paper["authors"][:2]
    design = latest(state, "design")
    if supports_math(state) and key in ("design", "draft", "review", "revise"):
        payload["formulas"] = {"registered_in": "design"} if key == "design" else formulas.describe(design)
        if design and key != "design" and not legacy_formulas(state):
            payload["formulas"]["standalone"] = (
                "A number, fraction or power may stand alone if exactly equal to a registered value. "
                "Do not attach it to an unregistered expression, including a limit or chained equality.")
    if key in ("design", "experiment", "replicate"):
        guide = runtime.GUIDE
        if device == "ddp":
            guide = ddp.guide(state["ddp_config"])
        elif device:
            guide = pyexp.guide(device, budget=state.get("training_budget"),
                                python_version=state.get("experiment_python"))
        elif batched and "dataset" in payload:
            import _scholar_large as large
            guide = (large.GUIDE if state["code_sha256"]["_scholar_large.py"] == PRE_MATRIX_SQL
                     else large.guide(key, design if key != "design" else None))
        elif "dataset" in payload:
            guide = guide.replace("experiment(papers)", "experiment(papers, rows)")
        payload.update(language=guide, tolerance=evidence.TOLERANCE)
        if key == "design":
            if design:
                payload.update(previous_design=design, error=design_issue(state, design))
        else:
            payload["design"] = design
            if previous := latest(state, key):
                check = latest(state, "check")
                error = check["errors"][key]
                if device == "ddp":
                    error = ("Correct the JSON plan against the supplied schema. Match the exact registered "
                             "training settings and metrics and use the assigned evaluation method.")
                elif device:
                    # Runner diagnostics can contain machine details or non-preview data.
                    error = ("Check metric agreement and exact reproducibility against the registered design."
                             if len(check["values"]) == 2 else
                             "The local run failed. Check the entry point, inputs, device, limits and return contract.")
                payload.update(previous_implementation=previous, error=error)
        return payload
    comparison = latest(state, "check")
    if device:
        comparison = {k: comparison[k] for k in ("passed", "values")}
    payload.update(design=design, comparison=comparison, experiment=latest(state, "experiment"),
                   replicate=latest(state, "replicate"))
    if device or (comparison and "counts" in comparison):
        # Author notes describe proposed programs and predate the actual local run.
        for role in ("experiment", "replicate"):
            payload[role] = {"code": payload[role]["code"]}
    if key in ("review", "revise"):
        article = latest(state, "revise") or latest(state, "draft")
        payload.update(draft=article, format_issue=article_issue(state, article))
    if key == "revise":
        payload["review"] = latest(state, "review")
    return payload


def article_issue(state, article):
    issue = evidence.check_article(article, latest(state, "design"), typeset=supports_math(state),
                                   legacy=legacy_formulas(state))
    if not issue and state.get("python_experiment") and latest(state, "check")["passed"]:
        for field in ("abstract", "methods", "results", "discussion", "limitations", "conclusion"):
            if re.search(r"\b(?:programs?|implementations?|scripts?|code)\s+"
                         r"(?:(?:as|are|is|was|were|remain|remained)\s+)?(?:unexecuted|not (?:run|executed))\b",
                         article[field], re.I):
                if state["python_experiment"] == "ddp":
                    return "The built-in DDP trainer ran both JSON plans and verified the evaluation metrics."
                return ("The two programs ran locally and their measured metrics agreed. Correct the stale "
                        "pre-execution description throughout the article, including the abstract and conclusion. "
                        "Distinguish local verification from external replication.")
    return issue


def design_issue(state, design):
    workload = state.get("ddp_config", {}).get("workload")
    issue = evidence.check_design(design, state["sources"], state.get("review_sources"), state.get("dataset"),
                                  workload=workload)
    if issue or state["schema_version"] != 3:
        return issue
    if state.get("python_experiment") == "ddp" and not workload:
        if design["kind"] not in ("dataset", "synthetic"):
            return "DDP mode requires a supported numeric dataset or synthetic classification or regression design."
        if len(design["metrics"]) != 1 or design["metrics"][0]["key"] not in ("accuracy", "mse"):
            return "Register exactly one DDP metric, accuracy for classification or mse for regression."
    quotes = {n["source_id"]: n["quote"] for n in read_notes(state) if n["quote"]}
    selected = [e for e in design["evidence"] if e["field"] == "full_text"]
    if not selected or any(quotes.get(e["source_id"]) != e["quote"].strip() for e in selected):
        return "검토 기록에서 확인한 본문 인용을 해당 문헌과 정확히 연결하세요."
    return ""


def finish(state, status, reason):
    state.update(status=status, next=None, phase=PHASE[status], conclusion=reason)


def checked_notes(state, response):
    batch = reading.next_batch(state["review_sources"], len(read_notes(state)))
    notes = response["notes"]
    if not batch or [n["source_id"] for n in notes] != [t["source_id"] for t in batch]:
        raise ValueError("검토한 논문 목록과 응답 순서가 다릅니다.")
    checked = []
    for note, text in zip(notes, batch, strict=True):
        quote = note["quote"].strip()
        if len(note["summary"]) > 700 or (note["quote"] and not quote):
            raise ValueError("논문별 요약은 700자 이내로 작성하고 근거가 없으면 사유를 남기세요.")
        item = {**note, "quote": quote}
        if quote:
            location = evidence.locate(text, quote)
            if not 8 <= len(quote) <= 160 or not location:
                # Retain the rejected string only for replay. Discard its unsupported summary.
                item.update(quote="", rejected_quote=quote, summary="본문 인용 불일치로 해당 요약과 인용을 제외했습니다.")
            else:
                item["section"], item["heading"], item["offset"] = location
        checked.append(item)
    return checked


def phase(state, key):
    if state.get("python_experiment") == "ddp":
        if key in ("experiment", "replicate"):
            return "DDP 실험 JSON 작성" if key == "experiment" else "DDP 검산 JSON 작성"
        if key == "check":
            config = state["ddp_config"]
            wait = ", 추가 서버 참여 대기 최대 300초" if config["nodes"] > 1 else ""
            return f"DDP 학습과 검산 (노드 {config['nodes']}대 × 작업자 {config['workers']}개{wait})"
    if key == "check" and state.get("python_experiment"):
        if budget := state.get("training_budget"):
            return f"CUDA 학습과 검산 (GPU {len(budget['gpu_ids'])}개, 구현당 최대 {budget['hours']}시간)"
        return f"격리 Python 실험과 지표 검증 ({state['python_experiment'].upper()})"
    return PHASE[key]


def origin_terms(origins, question):
    """Keep the raw model answer, but search only whole words within the 120-character limit."""
    if not 1 <= len(origins) <= 2:
        raise ValueError("원논문 검색어 1~2개가 필요합니다.")
    result = []
    for title in origins:
        # Validate the full string before shortening, including any discarded suffix.
        if (not 2 <= len(title.strip()) <= 240 or not title.isprintable()
                or re.search(r"[@\\/:?]|www\.|\d{8,}", title, re.I)):
            raise ValueError("원논문 검색어에 주소나 식별 정보를 넣을 수 없습니다. 길이는 2~240자입니다.")
        term = title
        if len(title.strip()) > 120:
            term = " ".join(title.split())
            if len(term) > 120:
                term = term[:121].rpartition(" ")[0]
        if (len(term.strip()) < 2 or not any(c.isalpha() for c in term)
                or question.strip().casefold() in (title.strip().casefold(), term.strip().casefold())):
            raise ValueError("질문 원문 대신 짧은 원논문 검색어를 지정하세요.")
        result.append(term)
    return result


def advance(state, response=None, *, project=None, verify=False, endpoint=None, local_inputs=None):
    """Replay uses recorded responses. Only an explicit DDP endpoint enables peer communication."""
    key = state["next"]
    batched = state["schema_version"] == 3
    deep = state["schema_version"] >= 2
    if key in model.SCHEMAS:
        model.validate(key, response, deep=deep, batched=batched, local="workload" in state.get("ddp_config", {}))
    step = {"index": len(state["steps"]) + 1, "key": key, "stage": phase(state, key)}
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
            origins, terms = origin_terms(response["origins"], state["question"]), response["dataset_queries"]
            if (len(terms) > 3
                    or any(not 2 <= len(q.strip()) <= 120 or not q.isprintable()
                           or q.strip().casefold() == state["question"].strip().casefold()
                           or re.search(r"[@\\/:?]|www\.|\d{8,}", q, re.I) for q in terms)):
                raise ValueError("원논문 검색어 1~2개와 필요한 공개 데이터 검색어만 입력하세요.")
            summary += " / 원논문 " + " · ".join(origins)
            if terms:
                summary += " / 데이터 " + " · ".join(terms)
                if "workload" in state.get("ddp_config", {}):
                    finish(state, "inconclusive", "로컬 DDP 연구에는 공개 데이터 검색을 추가할 수 없습니다.")
                elif not state["allow_data"]:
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
            if batched:
                if review.get("body_mode") != "batched" or len(review["texts"]) > state["paper_limit"]:
                    raise ValueError("전문 조사 범위가 요청과 다릅니다.")
                if not review["texts"]:
                    finish(state, "inconclusive", "검토할 수 있는 공개 본문을 확보하지 못했습니다.")
                following = "read"
            elif latest(state, "query")["dataset_queries"]:
                following = "dataset"
    elif key == "read":
        try:
            notes = checked_notes(state, response)
        except ValueError as exc:
            step["response"] = {"notes": [], "rejected": response}
            summary = str(exc)
            finish(state, "inconclusive", summary)
        else:
            step["response"] = {"notes": notes}
            collected = read_notes(state) + notes
            count, total = len(collected), len(state["review_sources"]["texts"])
            summary = f"본문 {count}/{total}편 검토, 인용 대조 {sum(bool(n['quote']) for n in collected)}편."
            if count < total:
                following = "read"
            elif not any(n["quote"] for n in collected):
                finish(state, "inconclusive", "검토한 본문에서 질문과 연결되는 근거 구절을 찾지 못했습니다.")
            else:
                following = "dataset" if latest(state, "query")["dataset_queries"] else "design"
    elif key == "dataset":
        dataset = state["dataset"]
        if not batched:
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
        inputs = (latest(state, "design"), state["sources"], latest(state, "experiment"), latest(state, "replicate"))
        device = state.get("python_experiment")
        if device == "ddp":
            config = state["ddp_config"]
            if ("workload" in config) != (local_inputs is not None):
                raise ValueError("DDP 학습에 사용할 로컬 입력을 명시하세요.")
            result = ddp.compare(*inputs, state["dataset"], project, config, endpoint=endpoint, verify=verify,
                                 local_inputs=local_inputs, python_version=state["experiment_python"])
            ranks = config["nodes"] * config["workers"]
            if result["passed"]:
                info = result["runtime"]
                if (info["device"] != "ddp" or info["ddp_config"] != config or info["world_size"] != ranks
                        or len(info["gpus"]) != (ranks if config["device"] == "cuda" else 0)):
                    raise ValueError("실행한 DDP 작업자와 승인한 구성이 다릅니다.")
            measured = f"DDP 작업자 {ranks}개의 직접 평가와 집계 평가를 대조했습니다. "
        elif device:
            budget = state.get("training_budget")
            result = pyexp.compare(*inputs, state["dataset"], project, device, verify=verify, budget=budget,
                                   python_version=state["experiment_python"])
            if budget and (result["runtime"].get("training_budget") != budget
                           or len(result["runtime"].get("gpus", [])) != len(budget["gpu_ids"])):
                raise ValueError("실행한 GPU 구성과 승인한 학습 설정이 다릅니다.")
            measured = ("두 CUDA 학습의 평가 지표를 대조했습니다. " if device == "cuda" else
                        "두 CPU Python 실험의 지표를 대조했습니다. ")
        elif batched and state["dataset"] is not None:
            import _scholar_large as large
            result = large.compare(*inputs, state["dataset"], project,
                                   legacy=state["code_sha256"]["_scholar_large.py"] == PRE_MATRIX_SQL)
            measured = ("두 SQL의 혼동행렬과 제외·결측·무효 건수, 지표를 대조했습니다. "
                        if "counts" in result else "두 SQL 집계 결과를 대조했습니다. ")
        else:
            result = evidence.compare(*inputs, state.get("dataset"))
            measured = "두 구현을 각각 두 번 실행해 지표를 대조했습니다. "
        if device and result["runtime"]["python"] != state["experiment_python"]:
            raise ValueError("실험을 실행한 Python 버전이 연구 시작 시 선택한 버전과 다릅니다.")
        step["response"] = result
        if result["passed"]:
            summary = measured + ", ".join(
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
        issue = article_issue(state, response)
        if issue:
            summary, following = "원고 근거 검사 실패. " + issue, "revise"
            # A separate correction may be needed after numeric formatting, formula and execution checks.
            prior = sum(s["key"] == "revise" for s in state["steps"])
            if prior >= (2 if state.get("python_experiment") or supports_math(state) else 1):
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
        state.update(next=following, phase=phase(state, following))
        if following == "read":
            state["phase"] += f" ({len(read_notes(state))}/{len(state['review_sources']['texts'])}편 완료)"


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
    device = state.get("python_experiment")
    if device:
        result["python_experiment"] = device
        for key in ("training_budget", "ddp_config"):
            if key in state:
                result[key] = state[key]
    if state.get("dataset") is not None:
        result.update(dataset_sha256=state["dataset"]["sha256"], download_sha256=state["dataset"]["download_sha256"],
                      row_count=state["dataset"]["row_count"],
                      missing_data=plan["missing_data"])
    files["results.json"] = research.serialize(result)
    if result["verified"]:
        extension = ".json" if device == "ddp" else ".py"
        if not device and state["schema_version"] == 3 and state["dataset"] is not None:
            extension = ".sql"
        for key in ("experiment", "replicate"):
            files[key + extension] = latest(state, key)["code"]
    if state["status"] == "completed":
        workload = state.get("ddp_config", {}).get("workload")
        spec = ddp.parse(files["experiment.json"], False, workload) if workload else None
        paper, refs = evidence.render(state["question"], state["sources"], plan, checks[-1],
                                      latest(state, "revise"), latest(state, "query")["queries"],
                                      state.get("review_sources"), state.get("dataset"), latest(state, "query").get("origins"),
                                      python_experiment=device, local_spec=spec, typeset=supports_math(state), agent=agent_name(state))
        files.update({"references.bib": refs, "paper.md": paper})
    return {name: text.encode("utf-8") for name, text in files.items()}


def check_files(project, expected, *, publish=(), batched=False, distributed=False):
    folder = project / "scholar"
    if folder.exists() and not folder.is_dir():
        raise ValueError("scholar 경로에 폴더가 아닌 파일이 있습니다.")
    extra = ("experiment.sql", "replicate.sql") if batched else ()
    if distributed:
        extra += ("experiment.json", "replicate.json")
    for name in ARTIFACTS + extra:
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


def state_digest(state):
    return reading.digest_collection(state) if state.get("schema_version") == 3 else digest(state)


def checkpoint(project, state, *, new=False):
    record = {**state, "state_sha256": state_digest(state)}
    if state["schema_version"] == 3:
        encoder = json.JSONEncoder(ensure_ascii=False, allow_nan=False, separators=(",", ":"))
        output = b"".join(chunk.encode("utf-8") for chunk in encoder.iterencode(record))
    else:
        output = research.serialize(record).encode("utf-8")
    write_atomic(project / STATE, output, new=new)


def save(project, state, *, new=False):
    files = outputs(state)
    # Only a recorded unfinished write may recreate a missing file on resume.
    pending = sorted(files.keys() - state.get("artifacts", {}).keys())
    state["artifacts"] = {k: hashlib.sha256(v).hexdigest() for k, v in files.items()}
    if pending:
        state["pending"] = pending
    checkpoint(project, state, new=new)
    check_files(project, files, publish=pending, batched=state["schema_version"] == 3,
                distributed=state.get("python_experiment") == "ddp")
    if pending:
        del state["pending"]
        checkpoint(project, state)


def replay(state, base, project, *, endpoint=None, local_inputs=None):
    """Reconstruct the decisions from recorded answers and recompute all comparison attempts."""
    for saved in state["steps"]:
        key = base["next"]
        if key != saved["key"]:
            raise ValueError("연구 단계 순서가 달라졌습니다.")
        if key == "search":
            base["sources"] = state["sources"]
            if state["schema_version"] >= 2:
                base["review_sources"] = state["review_sources"]
        if key == "dataset":
            base["dataset"] = state["dataset"]
        recorded = key in model.SCHEMAS or (state["schema_version"] >= 2 and key in ("search", "dataset"))
        response = saved.get("response") if recorded else None
        if key == "read":
            response = response.get("rejected") or {"notes": [
                {"source_id": n["source_id"], "summary": n["summary"], "quote": n.get("rejected_quote", n["quote"])}
                for n in response["notes"]]}
        advance(base, response, project=project, verify=True, endpoint=endpoint, local_inputs=local_inputs)
        if base["steps"][-1] != saved:
            raise ValueError(f"{saved['index']}단계 재계산 결과가 일치하지 않습니다.")
    for key in ("codex_requests", "search_requests", "started_at", "python", "platform", "artifacts"):
        base[key] = state[key]
    if exhausted(base) and state["status"] == "budget_exhausted":
        stop_for_budget(base)
    if state_digest(base) != state_digest(state):
        raise ValueError("저장된 판단이나 결론이 재검산 결과와 다릅니다.")


def prepare_python(project, state, *, new=False, python_version=None):
    """Check the selected runner and the fixed weight file without loading a model."""
    path = project / "scholar" / "model.safetensors"
    ensure_unlinked(path)
    if new and path.exists():
        raise ValueError("기존 scholar/model.safetensors를 덮어쓰지 않습니다.")
    check = latest(state, "check") or {}
    expected = check.get("model_sha256")
    if expected and (not path.is_file() or digest_file(path) != expected):
        raise ValueError("scholar/model.safetensors가 없거나 해시가 일치하지 않습니다.")
    # Older studies record the worker only in their experiment results.
    previous = check.get("runtime", {}).get("python")
    recorded = state.get("experiment_python", previous)
    if previous is not None and previous != recorded:
        raise ValueError("기록된 실험용 Python 버전이 검산 기록과 다릅니다.")
    if recorded is not None:
        python_version = pyexp.sandbox.replay_version(python_version, recorded)
    if state["python_experiment"] == "ddp":
        runtime = ddp.preflight(state["ddp_config"], python_version=python_version)
    else:
        runtime = pyexp.preflight(state["python_experiment"], budget=state.get("training_budget"),
                                  python_version=python_version)
    return runtime["python"]


def load(project, question, args, *, endpoint=None):
    verify = args.command == "verify"
    state = json.loads((project / STATE).read_text(encoding="utf-8"))
    if not isinstance(state, dict) or state.pop("state_sha256", None) != state_digest(state):
        raise ValueError("scholar.json이 손상되었거나 변경되었습니다.")
    agent = recorded_agent(state)
    if not verify:
        require_agent(chosen_agent(args), state)
    device = args.python_experiment
    if ("python_experiment" in state) != bool(device) or state.get("python_experiment") != device:
        raise ValueError("저장된 연구와 같은 --python-experiment cpu, cuda 또는 ddp를 명시하세요. 일반 연구에는 생략하세요.")
    if ("ddp_config" in state) != (args.ddp_config is not None) or digest(state.get("ddp_config")) != digest(args.ddp_config):
        raise ValueError("시작할 때와 같은 DDP 설정과 입력을 지정하세요. 모듈·모델·데이터의 내용과 파인튜닝 방식도 일치해야 합니다.")
    budget = args.training_budget
    if ("training_budget" in state) != (budget is not None) or digest(state.get("training_budget")) != digest(budget):
        raise ValueError("시작할 때와 같은 --training-hours, --gpu-memory-percent, --gpu-ids 순서와 값을 사용하세요.")
    base = initial(question, version=state["schema_version"], allow_data=state.get("allow_data", False),
                   legacy=state["code_sha256"], paper_limit=state.get("paper_limit"), python_experiment=device,
                   training_budget=budget, ddp_config=args.ddp_config, agent=agent)
    batched = state["schema_version"] == 3
    if not verify and args.paper_limit is not None and (not batched or args.paper_limit != state["paper_limit"]):
        raise ValueError("기존 연구의 전문 한도는 바꿀 수 없습니다.")
    compatible = False
    manifest = digest(state["code_sha256"])
    size = len(base["code_sha256"])
    # Replay uses the saved search results. Older releases share the previous
    # index client unless an exact manifest below identifies an earlier one.
    driver = state["code_sha256"]["scholar.py"]
    if state["schema_version"] >= 2 and driver != digest_file(Path(__file__)):
        if batched and driver != PRE_CLASSIFY:
            base["code_sha256"]["_scholar_large.py"] = PRE_MATRIX_SQL
        if driver not in (PRE_MATRIX, PRE_CLASSIFY):
            base["code_sha256"].update(PRE_FOCUS_FILES)
    if state["code_sha256"]["scholar.py"] == PRE_CONSTANT_FILES["scholar.py"]:
        base["code_sha256"].update(PRE_CONSTANT_FILES)
    elif state["code_sha256"]["scholar.py"] == PRE_PARAPHRASE_FILES["scholar.py"]:
        base["code_sha256"].update(PRE_PARAPHRASE_FILES)
    elif driver in (PRE_LONG_TITLE, PRE_FOCUS, PRE_MATRIX, PRE_CLASSIFY):
        base["code_sha256"]["scholar.py"] = driver
        base["code_sha256"]["_scholar_model.py"] = PRE_CLASSIFY_MODEL
    elif manifest in PRE_MATH_MANIFESTS | PRE_CLAUDE_MANIFESTS:
        for name in SCRIPTS[:3]:
            base["code_sha256"][name] = state["code_sha256"][name]
        if manifest in PRE_CLAUDE_MANIFESTS:
            base["code_sha256"][MATH_SCRIPT] = PRE_CONSTANT_FILES[MATH_SCRIPT]
    elif manifest in (PRE_315_MANIFESTS.get(size), PRE_PATCH_MANIFESTS.get(size)):
        changed = DDP_CORE if manifest == PRE_315_MANIFESTS.get(size) else ("_scholar_ddp.py",)
        for name in (*SCRIPTS[:2], *PYTHON_SCRIPTS, *changed):
            if name in base["code_sha256"]:
                base["code_sha256"][name] = state["code_sha256"][name]
    elif device == "ddp" and "workload" not in args.ddp_config and manifest == PRE_WORKLOAD_MANIFESTS[20]:
        for name in DDP_WORKLOADS:
            del base["code_sha256"][name]
        for name in SCRIPTS[:3] + PYTHON_SCRIPTS + DDP_CORE:
            base["code_sha256"][name] = state["code_sha256"][name]
    elif device != "ddp" and manifest in (PRE_DDP_MANIFESTS.get(size), PRE_WORKLOAD_MANIFESTS.get(size)):
        for name in SCRIPTS[:3] + (PYTHON_SCRIPTS if device else ()):
            base["code_sha256"][name] = state["code_sha256"][name]
    elif ((not device and manifest in NON_PYTHON_MANIFESTS.get(state["schema_version"], ()))
          or (device in ("cpu", "cuda") and budget is None and manifest == PYTHON_MANIFEST)):
        changed = PYTHON_SCRIPTS if device else ("_scholar_reading.py",)
        for name in ("scholar.py", "_scholar_model.py", "_scholar_evidence.py", *changed):
            base["code_sha256"][name] = state["code_sha256"][name]
    elif state["schema_version"] == 2:
        review = state["review_sources"]
        compatible = (manifest in V2_MANIFESTS and (not review or review.get("body_mode") == "complete"))
        excerpt = (verify and state["status"] == "completed" and "body_mode" not in review
                   and manifest == EXCERPT_MANIFEST)
        if compatible or excerpt:
            # Only exact released sets qualify. Shared dependencies must still match on disk.
            for name in ("scholar.py", "_scholar_model.py", "_scholar_reading.py", "_scholar_data.py",
                         "_scholar_sources.py", "_scholar_runtime.py", "_scholar_evidence.py"):
                base["code_sha256"][name] = state["code_sha256"][name]
    for key in ("schema_version", "question", "code_sha256", "max_requests"):
        if state[key] != base[key]:
            raise ValueError(f"연구 질문, 도구 버전 또는 예산이 변경되었습니다. {key}")
    if (not verify and driver in (PRE_LONG_TITLE, PRE_FOCUS, PRE_MATRIX) and not state["steps"]
            and not state["search_requests"] and state["next"] == "query"):
        # Only before the first accepted answer. Keep all previously charged attempts.
        for name in ("scholar.py", "_scholar_model.py", "_scholar_large.py", *PRE_FOCUS_FILES):
            if name not in base["code_sha256"]:
                continue
            state["code_sha256"][name] = base["code_sha256"][name] = digest_file(Path(__file__).with_name(name))
    if not verify:
        if state["schema_version"] >= 2:
            if not args.allow_full_text or args.allow_data != state["allow_data"]:
                raise ValueError("시작할 때와 같은 동의 옵션을 사용하세요. " + (BATCH_NOTICE if batched else FULL_TEXT_NOTICE))
        elif args.allow_full_text or args.allow_data:
            raise ValueError("v1 연구는 기존 --allow-codex --allow-search 옵션만 사용하세요.")
    calls = sum(s["key"] in model.SCHEMAS for s in state["steps"])
    searches = sum(s["key"] in ("search", "dataset") for s in state["steps"])
    if not (calls <= state["codex_requests"] <= base["max_requests"] and searches <= state["search_requests"] <= 2):
        raise ValueError("요청 기록과 예산이 일치하지 않습니다.")
    if state["schema_version"] >= 2:
        if state["sources"] or state["review_sources"]:
            reading.validate(state["sources"], state["review_sources"])
            review = state["review_sources"]
            if batched != (review.get("body_mode") == "batched") or (batched and len(review["texts"]) > state["paper_limit"]):
                raise ValueError("본문 목록이 연구 범위와 다릅니다.")
        if state["dataset"] is not None:
            if not state["allow_data"]:
                raise ValueError("데이터 동의 기록이 일치하지 않습니다.")
            if batched:
                import _scholar_large as large
                large.validate(state["dataset"], project, verify=verify)
            else:
                data.validate(state["dataset"])
    elif state["sources"]:
        sources.validate(state["sources"])
    if verify and "pending" in state:
        raise ValueError("산출물 기록이 중단되었습니다. run으로 재개한 뒤 검산하세요.")
    if not device and (verify or ((state["schema_version"] == 1 or compatible) and "pending" not in state)):
        replay(state, base, project)
    files = outputs(state)
    if {k: hashlib.sha256(v).hexdigest() for k, v in files.items()} != state["artifacts"]:
        raise ValueError("산출물 해시가 기록과 일치하지 않습니다.")
    pending = state.pop("pending", [])
    check_files(project, files, publish=pending, batched=batched, distributed=device == "ddp")
    if device:
        state["experiment_python"] = prepare_python(project, state, python_version=args.python_version)
        if verify:
            base["experiment_python"] = state["experiment_python"]
            replay(state, base, project, endpoint=endpoint, local_inputs=args.ddp_inputs)
    if pending:
        checkpoint(project, state)
    return state, bool(pending)


def one_step(project, state, *, endpoint=None, local_inputs=None):
    if state["status"] != "running":
        raise ValueError("이미 종료된 연구입니다. verify로 기록을 확인하세요.")
    if exhausted(state):
        stop_for_budget(state)
    else:
        key = state["next"]
        response = None
        if key in model.SCHEMAS:
            with reserve_codex(project, state, save):
                response = model.ask(key, context(state), project, **agent_field(recorded_agent(state)))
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
                        options = {"paper_limit": state["paper_limit"]} if state["schema_version"] == 3 else {}
                        origins = origin_terms(query["origins"], state["question"])
                        records, review = reading.search(query["queries"], origins, **options)
                        reading.validate(records, review)
                        state.update(sources=records, review_sources=review)
                    elif state["schema_version"] == 3:
                        import _scholar_large as large
                        table = large.search(query["dataset_queries"], project)
                        large.validate(table, project)
                        state["dataset"] = table
                    else:
                        table = data.search(query["dataset_queries"])
                        data.validate(table)
                        state["dataset"] = table
                except ValueError as exc:
                    response = {"error": str(exc)[:500] or "자료를 확보하지 못했습니다."}
        advance(state, response, project=project, endpoint=endpoint, local_inputs=local_inputs)
        if exhausted(state):
            stop_for_budget(state)
    save(project, state)


def execute(project, args, *, endpoint=None):
    verify = args.command == "verify"
    agent = chosen_agent(args)
    if not verify and not (agent and args.allow_search):
        raise ValueError("질문·공개 근거·생성 자료를 AI에 전송하고 OpenAlex·Crossref를 검색하는 데 동의할 때만 "
                         "--allow-codex 또는 --allow-claude 중 하나와 --allow-search를 사용하세요. " + (BATCH_NOTICE if args.paper_limit is not None else FULL_TEXT_NOTICE) +
                         " UCI·Zenodo 검색과 AI에 자료 설명·표본 전송은 --allow-data로 선택하세요. "
                         "질문에서 민감한 정보는 빼세요.")
    question = research.read_project(project / "research.json")["question"]
    if args.ddp_inputs and not verify:
        public_text = question.replace("\\", "/").casefold()
        paths = [Path(p) for p in args.ddp_inputs.values()]
        paths.extend(p for p in (args.ddp_module, args.ddp_model, args.ddp_data) if p and len(p.parts) > 1)
        if any(path.as_posix().casefold() in public_text for path in paths):
            raise ValueError("연구 질문에 로컬 DDP 입력 경로가 포함되어 있습니다. 경로는 실행 옵션에만 지정하세요.")
    exists = (project / STATE).exists()
    recovered = False
    if args.command == "start" or (args.command == "run" and not exists):
        if exists:
            raise ValueError("기존 scholar.json을 덮어쓰지 않습니다. run으로 재개하거나 verify로 검산하세요.")
        batched = args.paper_limit is not None
        if not args.allow_full_text:
            raise ValueError(BATCH_NOTICE if batched else FULL_TEXT_NOTICE)
        check_files(project, {}, batched=batched, distributed=args.python_experiment == "ddp")
        if batched:
            dataset_path = project / "scholar" / "dataset.csv"
            ensure_unlinked(dataset_path)
            if dataset_path.exists():
                raise ValueError("기존 scholar/dataset.csv를 덮어쓰지 않습니다.")
        base = initial(question, version=3 if batched else 2, allow_data=args.allow_data, paper_limit=args.paper_limit,
                       python_experiment=args.python_experiment, training_budget=args.training_budget,
                       ddp_config=args.ddp_config, agent=agent)
        if args.python_experiment:
            base["experiment_python"] = prepare_python(project, base, new=True, python_version=args.python_version)
        state = {**base, "started_at": datetime.now(timezone.utc).isoformat(),
                 "python": sys.version.split()[0], "platform": sys.platform}
        save(project, state, new=True)
    else:
        state, recovered = load(project, question, args, endpoint=endpoint)
    if args.command in ("run", "step") and not (recovered and state["status"] != "running"):
        while True:
            one_step(project, state, endpoint=endpoint, local_inputs=args.ddp_inputs)
            if args.command == "step" or state["status"] != "running":
                break
    result = {"status": state["status"], "step_count": len(state["steps"]), "file": str(project / STATE)}
    if state["schema_version"] == 3:
        result.update(paper_limit=state["paper_limit"], bodies_read=len(read_notes(state)),
                      bodies_available=len(state["review_sources"].get("texts", [])),
                      codex_requests=state["codex_requests"], max_requests=state["max_requests"])
    if args.python_experiment:
        result["python_experiment"] = args.python_experiment
        result["experiment_python"] = state["experiment_python"]
        for key in ("training_budget", "ddp_config"):
            if key in state:
                result[key] = state[key]
    if verify:
        result["verified"] = True
    return result


class Parser(argparse.ArgumentParser):
    def error(self, message):
        if "--master-port" in message or "--master-addr" in message:
            message = "DDP 접속 옵션을 확인하세요. --master-addr는 사설 IPv4, --master-port는 1024~65535 정수입니다."
        self.exit(2, json.dumps({"error": message}) + "\n")


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if argv and argv[0] == "classify":
        import classification
        return classification.main(argv[1:])
    parser = Parser(description=__doc__, allow_abbrev=False,
                    epilog="For subgroup analysis of a saved CSV use scholar.py classify --help.")
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("start", "step", "run", "verify"):
        cmd = commands.add_parser(name, allow_abbrev=False)
        cmd.add_argument("project", type=Path)
        cmd.add_argument("--python-experiment", choices=("cpu", "cuda", "ddp"),
                         help="Select isolated Windows Python (cpu/cuda) or PyTorch DDP (JSON plans). "
                              "A trusted local DDP module runs with your account privileges outside AppContainer. "
                              "Keep private input paths and contents out of the research question. "
                              "Repeat the full configuration on resume and verification. Multi-node DDP requires "
                              "fresh consent to communicate on a trusted private network, including on verify.")
        pyexp.add_training_args(cmd)
        ddp.add_args(cmd)
        if name != "verify":
            cmd.add_argument("--allow-codex", action="store_true", help="Prepare Codex CLI if missing and share this question and study outputs with Codex")
            cmd.add_argument("--allow-claude", action="store_true",
                             help="Use Claude Code with a claude.ai subscription instead of Codex under the same consent")
            cmd.add_argument("--allow-search", action="store_true", help="Send search terms to OpenAlex and Crossref")
            cmd.add_argument("--allow-full-text", action="store_true",
                             help="Share licensed PMC/arXiv bodies with the selected AI. Default up to two papers, "
                                  "280,000 characters total. With --paper-limit share once per reading batch.")
            cmd.add_argument("--paper-limit", type=int, metavar="N",
                             help="Opt into v3: 1-50 bodies of up to 280,000 characters each, N+10 AI requests "
                                  "(max 60), optional public CSV up to 2 GiB (read-only SQL by default).")
            cmd.add_argument("--allow-data", action="store_true", help="Search UCI and Zenodo and share a small preview with the selected AI")
    args = parser.parse_args(argv)
    project = args.project.absolute()
    try:
        device = args.python_experiment
        if args.python_version and not device:
            raise ValueError("--python-version은 --python-experiment를 선택한 경우에만 사용하세요.")
        args.ddp_config, endpoint = ddp.configure(args, device)
        args.training_budget = None if device == "ddp" else pyexp.training_budget(args, device)
        for filename in ("research.json", STATE, "scholar"):
            ensure_unlinked(project / filename)
        with (project / "research.json").open("rb") as guard:
            lock_project(guard)
            result = execute(project, args, endpoint=endpoint)
    except (OSError, ValueError, KeyError, IndexError, TypeError, ArithmeticError, RecursionError) as exc:
        message = str(exc)
        for value in (args.master_addr, args.master_port, args.ddp_module, args.ddp_model, args.ddp_data):
            if value is not None and str(value):
                message = message.replace(str(value), "[비공개]")
        sys.stderr.write(json.dumps({"error": message}) + "\n")
        return 2
    print(json.dumps(result))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
