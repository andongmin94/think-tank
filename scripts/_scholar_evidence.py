"""Bind the design, compare independent calculations and render only grounded drafts."""

import ast
import hashlib
import html
import math
import re

import _scholar_math as formulas
import _scholar_reading as reading
import _scholar_runtime as runtime
import _scholar_sources as sources

TOLERANCE = {"rel_tol": 1e-9, "abs_tol": 1e-10}
TOKEN = formulas.TOKEN
BASIS = {"literature": "Observational analysis of retrieved records", "dataset": "Analysis of a public dataset",
         "mathematical": "Mathematical calculation", "synthetic": "Synthetic experiment",
         "local": "Distributed training with local inputs"}


def locate(text, quote):
    for number, section in enumerate(text["sections"], 1):
        offset = section["text"].find(quote)
        if offset >= 0:
            return number, section["heading"], offset + 1
    return None


def check_design(plan, records, review=None, dataset=None, *, workload=None):
    if plan["kind"] == "unsupported":
        return plan["limitations"]
    if (plan["kind"] == "local") != (workload is not None):
        return "Use kind local only for an explicitly selected local DDP workload."
    if workload and [metric["key"] for metric in plan["metrics"]] != ["loss"]:
        return "Register only loss, the validation loss for the selected local DDP workload."
    if (plan["kind"] == "dataset") != (dataset is not None):
        return "실증 설계와 사용 가능한 공개 데이터가 일치하지 않습니다. 다른 종류의 실험으로 대체할 수 없습니다."
    if dataset is not None and re.search(r"\d|https?://|[\[\]{}]", plan["missing_data"], re.I):
        return "숫자와 인용 표시 없이 결측 처리 기준을 명시하세요."
    if plan["hypothesis"].strip().casefold() == plan["alternative"].strip().casefold():
        return "경쟁 가설이 동일해 판별할 수 없습니다."
    keys = [m["key"] for m in plan["metrics"]]
    if (not 1 <= len(keys) <= 6 or len(set(keys)) != len(keys)
            or any(not re.fullmatch(r"[a-z][a-z0-9_]{0,39}", key) for key in keys)):
        return "분석 전에 구별되는 지표 1~6개를 확정할 수 없습니다."
    lookup = {r["id"]: r for r in records}
    # A quote has to occur in the part supplied to the model, even when more text is stored.
    texts = {t["source_id"]: t for t in reading.context(review)["texts"]} if review else {}
    used = set()
    for item in plan["evidence"]:
        ref, quote = item["source_id"], item["quote"].strip()
        if ref in used or ref not in lookup:
            return "근거가 중복되었거나 검색 기록에 없는 문헌을 사용했습니다."
        if ref in texts or item["field"] == "full_text":
            if (ref not in texts or item["field"] != "full_text" or not 8 <= len(quote) <= 160
                    or not locate(texts[ref], quote)):
                return f"{ref} 본문 근거는 확보한 한 절에서 그대로 인용하세요. 본문이 없으면 초록이나 제목만 사용하세요."
        elif not 8 <= len(quote) <= 160 or quote not in lookup[ref][item["field"]]:
            return f"{ref}의 근거 구절이 보존한 제목 또는 초록과 일치하지 않습니다."
        used.add(ref)
    if not 1 <= len(used) <= (50 if (review or {}).get("body_mode") == "batched" else 6):
        return "연구 질문을 뒷받침하는 문헌 근거가 부족합니다."
    return ""


def inspect_code(code, keys, literature, *, dataset=False):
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
    derived = {"rows" if dataset else "papers"} if literature or dataset else set()
    literature = literature or dataset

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
                if dataset and isinstance(sub, ast.AugAssign) and isinstance(sub.target, ast.Subscript):
                    derived.update(n.id for n in ast.walk(sub.target.value) if isinstance(n, ast.Name))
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


def check_row_dependence(code, records, rows, values):
    """Probe only retained rows. Never publish subset values as research measurements."""
    unchanged = set(values)
    for subset in (rows[::2], rows[1:], rows[-1:]):
        if not subset or len(subset) == len(rows):
            continue
        try:
            observed = runtime.run(code, records, subset)
        except ValueError:
            continue
        unchanged = {k for k in unchanged if k not in observed or observed[k] == values[k]}
        if not unchanged:
            return
    raise ValueError("행 부분집합으로 입력 의존성을 확인하지 못한 지표입니다. " + ", ".join(sorted(unchanged)))


def compare(plan, records, primary, replica, dataset=None):
    keys = [metric["key"] for metric in plan["metrics"]]
    if (plan["kind"] == "dataset") != (dataset is not None):
        raise ValueError("실험과 공개 데이터가 일치하지 않습니다.")
    rows = dataset["rows"] if dataset is not None else None
    results, errors, hashes, shapes = {}, {}, {}, {}
    for name, item in (("experiment", primary), ("replicate", replica)):
        code = item["code"]
        hashes[name] = hashlib.sha256(code.encode("utf-8")).hexdigest()
        try:
            shapes[name] = inspect_code(code, keys, plan["kind"] == "literature", dataset=rows is not None)
            values = runtime.run(code, records, rows, paper_limit=50 if len(records) > 10 else 10)
            if (not isinstance(values, dict) or set(values) != set(keys)
                    or any(type(v) not in (int, float) or not math.isfinite(v) for v in values.values())):
                raise ValueError("등록된 지표에 유한한 수치를 반환해야 합니다.")
            if runtime.run(code, records, rows, paper_limit=50 if len(records) > 10 else 10) != values:
                raise ValueError("같은 조건의 두 실행 결과가 다릅니다.")
            if rows is not None:
                check_row_dependence(code, records, rows, values)
            results[name] = values
        except (ValueError, ArithmeticError, RecursionError) as exc:
            message = str(exc)[:400]
            if rows is not None and (failure := re.match(r"Experiment line \d+: \w+Error:", message)):
                # An exception can contain a non-preview cell value. Send only the line and category.
                message = failure[0] + " Check column names, types, missing values and permitted operations."
            errors[name] = message
    if not errors and shapes["experiment"] == shapes["replicate"]:
        errors["replicate"] = "두 구현의 구조가 같습니다. 다른 계산 경로가 필요합니다."
    if not errors:
        for key in keys:
            a, b = results["experiment"][key], results["replicate"][key]
            if not (a == b if type(a) is type(b) is int else math.isclose(a, b, **TOLERANCE)):
                errors["experiment"] = errors["replicate"] = f"{key} 불일치. 사전 정의와 계산 과정을 재점검하세요."
                break
    return {"passed": not errors, "code_sha256": hashes, "values": results, "errors": errors}


def check_article(article, plan, *, typeset=False, legacy=False):
    """Older records contain only the first rejection, including its exact wording."""
    issues = _article_issues(article, plan, typeset, legacy)
    return next(issues, "") if legacy or not typeset else "\n".join(issues)


def _article_issues(article, plan, typeset, legacy):
    expected = {i["source_id"] for i in plan["evidence"]}
    cited = [entry["source_id"] for entry in article["related_work"]]
    if set(cited) != expected or len(cited) != len(expected):
        yield "Use each selected evidence source exactly once in related_work, and no other ID."
    allowed = {m["key"] for m in plan["metrics"]}
    if not TOKEN.search(article["results"]):
        yield "Use at least one {{metric_key}} from the design in results."
    known = formulas.registry(plan, legacy=legacy) if typeset else None
    fields = [(k, v) for k, v in article.items() if k != "related_work"]
    fields.extend(("related_work", row["discussion"]) for row in article["related_work"])
    for section, text in fields:
        if not set(TOKEN.findall(text)) <= allowed:
            yield f"Unregistered metric in {section}."
        if typeset:
            if issue := formulas.check_text(text, known, formulas=section != "title", legacy=legacy):
                yield f"{section}: {issue}"
                continue
            text = "".join(text.split("$")[::2])
        if re.search(r"\d|[\[\]{}]|https?://|www\.|doi\s*:", TOKEN.sub("", text), re.I):
            yield f"Remove raw numbers, citation markers and links in {section}. Use only registered metric tokens."


def legacy_plain(text):
    return re.sub(r"([\\\[\]*_|#])", r"\\\1", html.escape(" ".join(text.split()), quote=False))


def describe_reading(review, origins, cited, plain):
    lines = ["### Source coverage and citation tracing", "",
             "Searches for original work used " + ", ".join(plain(q) for q in origins) + ". "
             "The following are retrieval leads. A citation or an early date does not establish priority.", ""]
    if not review.get("texts"):
        lines.extend(["No article body was available. Evidence is limited to abstracts and title metadata.", ""])
    elif review.get("body_mode") == "batched":
        lines.extend([f"The reading stage examined {len(review['texts'])} complete article bodies in batches. "
                      "Synthesis used the recorded summaries and passages checked against each body.", ""])
    else:
        lines.extend(["Article claims draw on the indicated passages. A retained body may be longer than "
                      "the excerpts available to the model. Uninspected material remains unverified.", ""])
    for text in reading.context(review)["texts"]:
        ref = text["source_id"]
        cited.add(ref)
        lines.append(f"- [{ref}] {len(text['sections'])} retained sections, {plain(text['format'])}, "
                     f"{plain(text['license'])}, <{text['url']}>. Model input included "
                     f"{plain(text['coverage']).rstrip('.')}.")
    for item in review.get("candidates", []):
        cited.add(item["source_id"])
        lines.append(f"- Candidate original [{item['source_id']}]. {plain(item['reason'])}")
    links = review.get("links", [])
    if review.get("body_mode") == "batched" and len(links) > 25:
        leads = {item["source_id"] for item in review["candidates"]}
        lines.append(f"- Showing 25 of {len(links)} verified links. The full graph is in scholar.json.")
        links = sorted(links, key=lambda edge: edge["cited"] not in leads)[:25]
    for edge in links:
        cited.update((edge["citing"], edge["cited"]))
        lines.append(f"- [{edge['citing']}] cites [{edge['cited']}] ({plain(edge['via'])}).")
    if not review.get("candidates"):
        lines.append("- No candidate original was identified in this search.")
    lines.extend(["", "Coverage is limited to the returned records and accessible passages.", ""])
    for note in review.get("notes", []):
        lines.extend([plain(note), ""])
    return lines


def dataset_bibtex(table):
    fields = {"title": table["title"], "author": " and ".join(table["authors"]),
              "publisher": table["provider"], "doi": table["doi"],
              "url": table["url"], "note": table["license"] + ", accessed " + table["retrieved_at"][:10]}
    body = ",\n".join(f"  {k} = {{{sources._tex(v)}}}" for k, v in fields.items() if v)
    return "@misc{D1,\n" + body + "\n}"


def render(question, records, plan, comparison, article, queries, review=None, dataset=None, origins=None, *,
           python_experiment=None, local_spec=None, typeset=False, agent="Codex"):
    """All numeric substitutions and citations come from checked local records."""
    plain = formulas.line if typeset else legacy_plain
    workload = None
    if python_experiment == "ddp":
        workload = comparison["runtime"]["ddp_config"].get("workload")
    if (not comparison["passed"] or check_design(plan, records, review, dataset, workload=workload)
            or check_article(article, plan, typeset=typeset)):
        raise ValueError("근거 또는 수치 검산이 완료되지 않았습니다.")
    values = comparison["values"]
    verify = "python scripts/scholar.py verify PROJECT"
    weight_label = "Primary weights"
    if python_experiment == "ddp":
        info = comparison["runtime"]
        config = info["ddp_config"]
        nodes, workers = config["nodes"], config["workers"]
        data_note = ("The built-in trainer prepared a numeric table from the retained CSV. "
                     "Only a preview was supplied to the model.")
        runs = "The direct evaluation and the aggregate evaluation used the same training design. "
        verify += (f" --python-experiment ddp --ddp-device {config['device']} --ddp-backend {config['backend']}"
                   f" --ddp-nodes {nodes} --ddp-workers {workers} --training-hours {config['hours']}")
        if config["device"] == "cuda":
            ids = ",".join(map(str, config["gpu_ids"]))
            verify += f" --gpu-ids {ids} --gpu-memory-percent {config['gpu_memory_percent']}"
        if nodes > 1:
            verify += " --master-addr MASTER_IP --master-port PORT --allow-ddp-network"
        if workload:
            if workload["kind"] == "module":
                verify += " --ddp-module MODULE.py --trust-ddp-module"
                if workload["data_sha256"]:
                    verify += " --ddp-data DATA_FILE"
            else:
                verify += f" --ddp-model BASE_DIR --ddp-data CORPUS_FILE --ddp-finetune {workload['finetune']}"
                if workload["finetune"] == "lora":
                    weight_label = "LoRA adapter weights only"
    elif python_experiment:
        engine = "Isolated local Python programs"
        data_note = ("The programs received the full retained CSV (scholar/dataset.csv). "
                     "Only a preview was supplied to the model.")
        runs = f"The two Python implementations ran on {python_experiment.upper()}. "
        verify += f" --python-experiment {python_experiment}"
    elif (dataset or {}).get("storage") == "csv":
        engine = "A restricted local SQLite engine"
        data_note = ("Two read-only SQLite queries analyzed the full retained CSV (scholar/dataset.csv). "
                     "Only a preview was supplied to the model.")
        runs = "The two queries used the same CSV. "
    else:
        engine = "A restricted local interpreter"
        data_note = ("The programs used the retained table. Only a preview was supplied to the model. "
                     "Row subsets were used separately to check input dependence.")
        runs = "Each implementation ran twice with the same inputs. "

    def prose(text):
        return plain(TOKEN.sub(lambda match: str(values["experiment"][match[1]]), text))

    def section(text):
        return formulas.body(text, values["experiment"]) if typeset else prose(text)

    fields = {e["source_id"]: e["field"] for e in plan["evidence"]}
    lines = [f"# {prose(article['title'])}", "", f"*Research draft · {BASIS[plan['kind']]}*", "",
             "## Abstract", "", section(article["abstract"]), "", "## Introduction", "",
             section(article["introduction"]), "", f"**Research question** {plain(question)}", "",
             "## Related work", ""]
    cited = set(fields)
    texts = {text["source_id"]: text for text in (review or {}).get("texts", [])}
    for row in article["related_work"]:
        ref = row["source_id"]
        scope = "abstract" if fields[ref] == "abstract" else "title metadata only"
        if fields[ref] == "full_text":
            quote = next(e["quote"].strip() for e in plan["evidence"] if e["source_id"] == ref)
            number, heading, offset = locate(texts[ref], quote)
            scope = f"article body, section {number}, {plain(heading)}, character {offset}"
        lines.extend([f"{section(row['discussion'])} [{ref}] ({scope})", ""])
    if review is not None:
        lines.extend(describe_reading(review, origins, cited, plain))
    indexes = ", ".join(sorted({row["provider"] for row in records}))
    dates = ", ".join(sorted({row["retrieved_at"][:10] for row in records}))
    lines.extend(["## Methods", "", section(article["methods"]), "",
                  f"The retained sample contained {len(records)} records from {indexes} ({dates}). "
                  f"Search terms were {', '.join(plain(q) for q in queries)}. "
                  + ("Only the indicated metadata and abstracts were inspected." if review is None
                     else "The sources and reading scope are listed above."), ""])
    if dataset is not None:
        lines.extend(["### Data and availability", "",
                      f"{plain(dataset['title'])} [D1], {plain(dataset['provider'])}. "
                      f"The analysis received {dataset['row_count']} rows and {len(dataset['columns'])} columns. "
                      f"Accessed {plain(dataset['retrieved_at'][:10])} under {plain(dataset['license'])}. "
                      f"The catalog search used {plain(dataset['matched_query'])}.", "",
                      f"Source CSV <{dataset['download_url']}>. SHA-256 {dataset['download_sha256']}. "
                      f"Normalized rows SHA-256 {dataset['sha256']}.", "",
                      f"The retained table contains {sum(dataset['missing_values'].values())} missing cells. "
                      + plain(plan["missing_data"]), "",
                      data_note, ""])
    if workload:
        lines.extend(["### Local inputs and validation", "",
                      f"Both plans specified {local_spec['optimizer']} at a learning rate of {local_spec['learning_rate']} "
                      f"with a per-rank batch limit of {local_spec['batch_size']} and a checkpoint interval of "
                      f"{local_spec['checkpoint_every']} updates.", ""])
        if workload["kind"] == "module":
            lines.extend(["The user-supplied PyTorch module defined the model, data splits and validation loss.",
                          f"Module SHA-256 {workload['module_sha256']}."])
        else:
            method = "LoRA (rank 8, alpha 16)" if workload["finetune"] == "lora" else "full fine-tuning"
            data_format = "JSONL" if workload["data_format"] == "jsonl" else "plain text"
            lines.extend([f"The local causal language model used {method} on {data_format} records and a maximum sequence length of "
                          f"{local_spec['max_length']} tokens. Every fifth nonempty record starting with the first "
                          "was held out. The validation loss was the mean negative log likelihood per scored token. "
                          "For prompt-completion pairs the prompt was masked.",
                          f"Base model SHA-256 {workload['model_sha256']}."])
        if workload["data_sha256"]:
            lines.append(f"Local data SHA-256 {workload['data_sha256']}.")
        lines.extend(["", "The writing model had no access to the local inputs. A single validation loss "
                      "cannot quantify improvement over an unmeasured baseline.", ""])
    if python_experiment == "ddp":
        heading, columns = "Distributed evaluation", "| Metric | Unit | Direct | Aggregate |"
    else:
        heading, columns = "Local calculations", "| Metric | Unit | Primary | Independent check |"
    lines.extend(["## Results", "", f"### {heading}", "", columns, "| --- | --- | ---: | ---: |"])
    for metric in plan["metrics"]:
        key = metric["key"]
        lines.append(f"| {plain(metric['label'])} | {plain(metric['unit'])} | "
                     f"{values['experiment'][key]} | {values['replicate'][key]} |")
    if python_experiment:
        info = comparison["runtime"]
        lines.extend(["", f"Python {plain(info['python'])}, PyTorch {plain(info['torch'])}, seed {info['seed']}."])
        if python_experiment == "ddp":
            lines.extend(["", f"PyTorch DistributedDataParallel used {info['world_size']} ranks "
                          f"(nodes × workers per node = {nodes} × {workers}) on {config['device'].upper()} "
                          f"with {config['backend'].upper()}. The time limit was {config['hours']} h per run.",
                          "Rank count alone cannot establish parallel speedup.", ""])
        if python_experiment in ("cuda", "ddp"):
            if budget := info.get("training_budget"):
                devices = ",".join(str(index) for index in budget["gpu_ids"])
                hours, percent = budget["hours"], budget["gpu_memory_percent"]
                verify += f" --training-hours {hours} --gpu-memory-percent {percent} --gpu-ids {devices}"
                lines.extend(["", f"Each implementation had a limit of {hours} h in a single process on one host. "
                              f"CUDA device order was {devices}. The PyTorch allocator limit was {percent}% "
                              "per selected GPU. Elapsed time and peak memory cannot be inferred from these limits.",
                              "Offline verification trains both implementations from scratch.", ""])
            for key in ("experiment", "replicate"):
                training = comparison["training"][key]
                trainable = f", including {training['trainable_parameters']} trainable" if workload else ""
                lines.append(f"The {key} run recorded {training['steps']} optimizer steps and "
                             f"{training['parameters']} parameters{trainable}.")
            lines.extend(["", f"{weight_label} in scholar/model.safetensors, SHA-256 {comparison['model_sha256']}.",
                          "Repeating the training protocol checks evaluation agreement under the same seed. "
                          "It does not establish robustness to other splits or seeds."])
    lines.extend(["", runs + "Integer pairs had to match exactly. "
                  f"Other pairs used relative tolerance {TOLERANCE['rel_tol']} and absolute tolerance "
                  f"{TOLERANCE['abs_tol']}.", "", "### Interpretation", "", section(article["results"]), "",
                  "## Discussion", "", section(article["discussion"]), "", "## Limitations", "",
                  section(article["limitations"]), "", "Agreement can miss a shared design error. "
                  "The retrieved sample does not establish comprehensive coverage.", "",
                  "## Conclusion", "", section(article["conclusion"]), "", "## Reproducibility and assistance", ""])
    if python_experiment == "ddp":
        lines.extend([f"{agent} proposed the design and two JSON plans in separate contexts and drafted and reviewed "
                      "this text. The built-in PyTorch trainer ran scholar/experiment.json and scholar/replicate.json. "
                      "They share a training implementation. Scientific and author approval remain pending.", "",
                      f"Use `{verify}` with the matching Think Tank version to retrain from scratch and compare "
                      "the metrics, weight hash, draft and bibliography. Verification uses the saved study records "
                      "without model or literature requests.", ""])
        if workload:
            lines.extend(["Supply matching local inputs on each host, replacing the input placeholders above. "
                          "The saved hashes identify inputs but cannot reconstruct them.", ""])
            if workload["kind"] == "module":
                lines.extend(["Review the local module on every host before authorizing it. The trust flag "
                              "allows code execution with the training account's privileges.", ""])
        if nodes > 1:
            lines.extend(["Replace MASTER_IP and PORT at execution time on a trusted isolated private network. "
                          "Start a fresh ddp_train.py join on each additional node for this comparison. "
                          "Peer communication has no built-in authentication or encryption.", ""])
    else:
        lines.extend([f"{agent} proposed the design, generated the two implementations in separate contexts, "
                      "and drafted and reviewed this text. The second implementation was written without the first "
                      f"program or its outputs. {engine} produced the measurements. The review was automated. "
                      "Scientific and author approval remain pending.", "",
                      "The accompanying scholar.json retains the design, evidence locations and review. "
                      f"Use {verify} from the matching Think Tank checkout "
                      "to replay both programs and check results.json, the draft and bibliography offline.", ""])
    lines.extend(["## References", ""])
    entries = sources.bibtex(records, limit=50 if (review or {}).get("body_mode") == "batched" else 10).strip().split("\n\n")
    selected = []
    for row, entry in zip(records, entries, strict=True):
        ref = row["id"]
        if ref not in cited:
            continue
        if not re.match(r"^@\w+\{" + ref + ",", entry):
            raise ValueError("BibTeX 키와 문헌 기록이 일치하지 않습니다.")
        selected.append(entry)
        details = [", ".join(row["authors"]), row["title"], row["venue"], str(row["year"] or "")]
        lines.extend([f"[{ref}] " + ". ".join(plain(s) for s in details if s) + f". <{row['url']}>", ""])
    if dataset is not None:
        selected.append(dataset_bibtex(dataset))
        doi = f" DOI {plain(dataset['doi'])}." if dataset["doi"] else ""
        authors = ", ".join(dataset["authors"])
        credit = plain(authors) + ". " if authors else ""
        lines.extend([f"[D1] {credit}{plain(dataset['title'])}. {plain(dataset['provider'])}.{doi} <{dataset['url']}>", ""])
    return "\n".join(lines), "\n\n".join(selected) + "\n"
