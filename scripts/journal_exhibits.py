"""Bind prepared aggregate tables and their public reproduction files to a measurement study.

No study code is executed. Replaying the measurement files checks the tables' input fingerprints.
Recomputing the tables from earlier, unprocessed records remains a separate study-specific check.
"""
import json
import re

from _publication_files import digest_file
from journal_challenge import chart
from journal_values import require, table
from study_replication import resolve_source


def artifacts(spec, folder):
    files = spec["artifacts"]
    require(isinstance(files, dict), "List the public reproduction files and their digests")
    for name, expected in files.items():
        require(re.fullmatch(r"S[2-9][0-9]*_[A-Za-z0-9_]+\.(json|py)", name)
                and digest_file(resolve_source(folder, name)) == expected,
                "Different reproduction file or invalid public name")
    return files


def read_tables(spec, folder, inputs):
    keys = {"file", "sha256", "methods", "description", "artifacts", "figure"}
    require(set(spec) - {"additional"} == keys and spec["methods"]
            and isinstance(spec["methods"], list)
            and all(isinstance(v, str) and v.isprintable() and v.strip()
                    for v in [*spec["methods"], spec["description"]]),
            "Supply public methods and a description of the reproduction files")
    sources = [spec]
    if "additional" in spec:
        require(set(spec["additional"]) == {"file", "sha256"}, "Invalid additional aggregate file")
        sources.append(spec["additional"])
    result = {"tables": [], "supplement": []}
    titles = set()
    for src in sources:
        require(re.fullmatch(r"[A-Za-z0-9_-]+\.json", src["file"]), "Choose a public JSON filename")
        path = resolve_source(folder, src["file"])
        require(digest_file(path) == src["sha256"], "Different aggregate file")
        obj = json.loads(path.read_text(encoding="utf-8"))
        require(obj["inputs"] == inputs, "Aggregate inputs do not match the measurement files")
        for key in result:
            for item in obj[key]:
                title = item["title"]
                require(title and title.isprintable() and title not in titles and item["note"].isprintable(),
                        "Give each aggregate table a distinct title and a plain text note")
                titles.add(title)
                result[key].append(table(**item))
    require(result["tables"], "Provide at least one aggregate table")
    return result


def attach(results, spec, prepared):
    for key in ("tables", "supplement"):
        results[key].extend(prepared[key])
    results["methods"].extend(spec["methods"])
    results["exhibits"] = True
    results["package_note"] = spec["description"]
    fig = spec["figure"]
    n = fig["table"]
    require(type(n) is int and 1 <= n <= len(results["tables"]), "Missing figure source table")
    results["figure"] = chart(n, results["tables"][n-1], fig["rows"], fig["series"],
                              fig["axis"], fig["caption"])
    results["checks"].append("Aggregate tables are bound to the measured inputs by file fingerprints. "
                             "Reconstruction from the original records is a separate check.")
