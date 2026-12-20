"""Bind the design, compare independent calculations and render only grounded drafts."""

import ast
import hashlib
import html
import math
import re

import _scholar_runtime as runtime
import _scholar_sources as sources

TOLERANCE = {"rel_tol": 1e-9, "abs_tol": 1e-10}
TOKEN = re.compile(r"\{\{([a-z][a-z0-9_]{0,39})\}\}")
BASIS = {"literature": "Observational analysis of retrieved records",
         "mathematical": "Mathematical calculation", "synthetic": "Synthetic experiment"}


def check_design(plan, records):
    if plan["kind"] == "unsupported":
        return plan["limitations"]
    if plan["hypothesis"].strip().casefold() == plan["alternative"].strip().casefold():
        return "경쟁 가설이 동일해 판별할 수 없습니다."
    keys = [m["key"] for m in plan["metrics"]]
    if (not 1 <= len(keys) <= 6 or len(set(keys)) != len(keys)
            or any(not re.fullmatch(r"[a-z][a-z0-9_]{0,39}", key) for key in keys)):
        return "분석 전에 구별되는 지표 1~6개를 확정할 수 없습니다."
    lookup = {r["id"]: r for r in records}
    used = set()
    for item in plan["evidence"]:
        ref, quote = item["source_id"], item["quote"].strip()
        if ref in used or ref not in lookup:
            return "근거가 중복되었거나 검색 기록에 없는 문헌을 사용했습니다."
        if not 8 <= len(quote) <= 160 or quote not in lookup[ref][item["field"]]:
            return f"{ref}의 근거 구절이 보존한 제목 또는 초록과 일치하지 않습니다."
        used.add(ref)
    if not 1 <= len(used) <= 6:
        return "연구 질문을 뒷받침하는 문헌 근거가 부족합니다."
    return ""


def inspect_code(code, keys, literature):
    """Check structure only. All execution belongs to the restricted interpreter."""
    try:
        tree = ast.parse(code)
    except (SyntaxError, RecursionError, ValueError) as exc:
        raise ValueError("Python 구문을 확인하세요.") from exc
    functions = [f for f in tree.body if isinstance(f, ast.FunctionDef)]
    main = [f for f in functions if f.name == "experiment"]
    if len(main) != 1 or not isinstance(main[0].body[-1], ast.Return):
        raise ValueError("experiment 함수의 마지막 문장에 지표 사전을 반환하세요.")
    fn = main[0]
    if sum(isinstance(n, ast.Return) for n in ast.walk(fn)) != 1:
        raise ValueError("experiment 함수에는 마지막 반환문 하나만 사용하세요.")
    output = fn.body[-1].value
    if (not isinstance(output, ast.Dict) or len(output.keys) != len(keys)
            or {getattr(k, "value", None) for k in output.keys} != set(keys)):
        raise ValueError("설계에 등록한 지표 키로만 딕셔너리 리터럴을 반환하세요.")

    # Follow names through assignments. Plain literals and aliases cannot serve as measurements.
    derived = {"papers"} if literature else set()

    def computed(node):
        for part in ast.walk(node):
            if isinstance(part, ast.Name) and isinstance(part.ctx, ast.Load) and part.id in derived:
                return True
            if (not literature and isinstance(part, ast.BinOp)
                    and any(isinstance(n, ast.Name) for n in ast.walk(part))
                    and not (isinstance(part.right, ast.Constant) and part.right.value in (0, 1))):
                return True
            if not literature and isinstance(part, ast.Call):
                if isinstance(part.func, ast.Attribute) and getattr(part.func.value, "id", "") == "math":
                    return True
                if (getattr(part.func, "id", "") in ("sum", "min", "max", "len", "any", "all")
                        and any(isinstance(n, (ast.Name, ast.Call, ast.comprehension))
                                for arg in part.args for n in ast.walk(arg))):
                    return True
        return False

    if not literature:
        # Simulations often return counters accumulated inside a helper's loop.
        for helper in functions:
            if helper is fn:
                continue
            loop = any(isinstance(n, ast.For) for n in ast.walk(helper))
            if any(computed(ret.value) or (loop and not isinstance(ret.value, ast.Constant))
                   for ret in ast.walk(helper) if isinstance(ret, ast.Return) and ret.value):
                derived.add(helper.name)
    for stmt in sorted(ast.walk(fn), key=lambda part: getattr(part, "lineno", 0)):
        if isinstance(stmt, ast.For) and (not literature or computed(stmt.iter)):
            derived.update(n.id for n in ast.walk(stmt.target) if isinstance(n, ast.Name))
            for sub in ast.walk(stmt):
                if isinstance(sub, ast.AugAssign) and isinstance(sub.target, ast.Name):
                    derived.add(sub.target.id)
        if isinstance(stmt, (ast.Assign, ast.AugAssign)):
            targets = stmt.targets if isinstance(stmt, ast.Assign) else [stmt.target]
            if computed(stmt.value):
                derived.update(n.id for t in targets for n in ast.walk(t) if isinstance(n, ast.Name))
            elif isinstance(stmt, ast.Assign) and isinstance(stmt.value, ast.Constant):
                derived.difference_update(t.id for t in targets if isinstance(t, ast.Name))
        if isinstance(stmt, ast.Call) and getattr(stmt.func, "attr", "") == "append" and computed(stmt):
            derived.add(getattr(stmt.func.value, "id", ""))
    if any(not computed(expr) for expr in output.values):
        raise ValueError("상수 답안을 제외하고 모든 지표를 입력 또는 실제 계산에서 도출하세요.")

    # Ignore formatting, comments and local identifiers when comparing implementations.
    for node in ast.walk(tree):
        if isinstance(node, ast.Name) and node.id not in ("papers", "math", "sum", "min", "max", "len"):
            node.id = "_"
        if isinstance(node, ast.arg):
            node.arg = "_"
        if isinstance(node, ast.FunctionDef):
            node.name = "_" if node.name != "experiment" else "experiment"
            node.body = [s for s in node.body if not (isinstance(s, ast.Expr) and isinstance(s.value, ast.Constant))]
    return ast.dump(tree)


def compare(plan, records, primary, replica):
    keys = [metric["key"] for metric in plan["metrics"]]
    results, errors, hashes, shapes = {}, {}, {}, {}
    for name, item in (("experiment", primary), ("replicate", replica)):
        code = item["code"]
        hashes[name] = hashlib.sha256(code.encode("utf-8")).hexdigest()
        try:
            shapes[name] = inspect_code(code, keys, plan["kind"] == "literature")
            values = runtime.run(code, records)
            if (not isinstance(values, dict) or set(values) != set(keys)
                    or any(type(v) not in (int, float) or not math.isfinite(v) for v in values.values())):
                raise ValueError("등록된 지표에 유한한 수치를 반환해야 합니다.")
            if runtime.run(code, records) != values:
                raise ValueError("같은 조건의 두 실행 결과가 다릅니다.")
            results[name] = values
        except (ValueError, ArithmeticError, RecursionError) as exc:
            errors[name] = str(exc)[:400]
    if not errors and shapes["experiment"] == shapes["replicate"]:
        errors["replicate"] = "두 구현의 구조가 같습니다. 다른 계산 경로가 필요합니다."
    if not errors:
        for key in keys:
            a, b = results["experiment"][key], results["replicate"][key]
            if not (a == b if type(a) is type(b) is int else math.isclose(a, b, **TOLERANCE)):
                errors["experiment"] = errors["replicate"] = f"{key} 불일치. 사전 정의와 계산 과정을 재점검하세요."
                break
    return {"passed": not errors, "code_sha256": hashes, "values": results, "errors": errors}


def check_article(article, plan):
    expected = {i["source_id"] for i in plan["evidence"]}
    cited = [entry["source_id"] for entry in article["related_work"]]
    if set(cited) != expected or len(cited) != len(expected):
        return "Use each selected evidence source exactly once in related_work, and no other ID."
    allowed = {m["key"] for m in plan["metrics"]}
    if not TOKEN.search(article["results"]):
        return "Use at least one {{metric_key}} from the design in results."
    fields = [(k, v) for k, v in article.items() if k != "related_work"]
    fields.extend(("related_work", row["discussion"]) for row in article["related_work"])
    for section, text in fields:
        if not set(TOKEN.findall(text)) <= allowed:
            return f"Unregistered metric in {section}."
        if re.search(r"\d|[\[\]{}]|https?://|www\.|doi\s*:", TOKEN.sub("", text), re.I):
            return f"Remove raw numbers, citation markers and links in {section}. Use only registered metric tokens."
    return ""


def plain(text):
    return re.sub(r"([\\\[\]*_|#])", r"\\\1", html.escape(" ".join(text.split()), quote=False))


def render(question, records, plan, comparison, article, queries):
    """All numeric substitutions and citations come from checked local records."""
    if not comparison["passed"] or check_design(plan, records) or check_article(article, plan):
        raise ValueError("근거 또는 수치 검산이 완료되지 않았습니다.")
    values = comparison["values"]

    def prose(text):
        return plain(TOKEN.sub(lambda match: str(values["experiment"][match[1]]), text))

    fields = {e["source_id"]: e["field"] for e in plan["evidence"]}
    lines = [f"# {prose(article['title'])}", "", f"*Research draft · {BASIS[plan['kind']]}*", "",
             "## Abstract", "", prose(article["abstract"]), "", "## Introduction", "",
             prose(article["introduction"]), "", f"**Research question** {plain(question)}", "",
             "## Related work", ""]
    for row in article["related_work"]:
        ref = row["source_id"]
        scope = "abstract" if fields[ref] == "abstract" else "title metadata only"
        lines.extend([f"{prose(row['discussion'])} [{ref}] ({scope})", ""])
    indexes = ", ".join(sorted({row["provider"] for row in records}))
    dates = ", ".join(sorted({row["retrieved_at"][:10] for row in records}))
    lines.extend(["## Methods", "", prose(article["methods"]), "",
                  f"The retained sample contained {len(records)} records from {indexes} ({dates}). "
                  f"Search terms were {', '.join(plain(q) for q in queries)}. "
                  "Only the indicated metadata and abstracts were inspected.", "",
                  "## Results", "", "### Local calculations", "",
                  "| Metric | Unit | Primary | Independent check |", "| --- | --- | ---: | ---: |"])
    for metric in plan["metrics"]:
        key = metric["key"]
        lines.append(f"| {plain(metric['label'])} | {plain(metric['unit'])} | "
                     f"{values['experiment'][key]} | {values['replicate'][key]} |")
    lines.extend(["", "Each implementation ran twice with the same inputs. Integer pairs had to match exactly. "
                  f"Other pairs used relative tolerance {TOLERANCE['rel_tol']} and absolute tolerance "
                  f"{TOLERANCE['abs_tol']}.", "", "### Interpretation", "", prose(article["results"]), "",
                  "## Discussion", "", prose(article["discussion"]), "", "## Limitations", "",
                  prose(article["limitations"]), "", "Agreement can miss a shared design error. "
                  "The retrieved sample does not establish comprehensive coverage.", "",
                  "## Conclusion", "", prose(article["conclusion"]), "", "## Reproducibility and assistance", "",
                  "Codex proposed the design, generated the two implementations in separate contexts, "
                  "and drafted and reviewed this text. The second implementation was written without the first "
                  "program or its outputs. A restricted local interpreter produced the measurements. "
                  "The review was automated. Scientific and author approval remain pending.", "",
                  "The accompanying scholar.json retains the design, evidence locations and review. "
                  "Use python scripts/scholar.py verify PROJECT from the matching Think Tank checkout "
                  "to replay both programs and check results.json, the draft and bibliography offline.", "",
                  "## References", ""])
    entries = sources.bibtex(records).strip().split("\n\n")
    selected = []
    for row, entry in zip(records, entries, strict=True):
        ref = row["id"]
        if ref not in fields:
            continue
        if not re.match(r"^@\w+\{" + ref + ",", entry):
            raise ValueError("BibTeX 키와 문헌 기록이 일치하지 않습니다.")
        selected.append(entry)
        details = [", ".join(row["authors"]), row["title"], row["venue"], str(row["year"] or "")]
        lines.extend([f"[{ref}] " + ". ".join(plain(s) for s in details if s) + f". <{row['url']}>", ""])
    return "\n".join(lines), "\n\n".join(selected) + "\n"
