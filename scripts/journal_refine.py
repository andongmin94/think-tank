"""Carry a verified anonymous manuscript into a new assessment without duplicating its data."""

from datetime import datetime, timezone
from pathlib import Path

from _publication_files import digest_file, ensure_unlinked
from autoresearch import write_atomic
from events import read
import journal_analysis as analysis
import journal_reporting as reporting
import journal_validation as validation
from journal_values import require
import research
from study_replication import checked


def inherit(project, command, path, capture):
    import journal

    folder = project / "journal"
    marker = folder / "refinement.json"
    ensure_unlinked(marker)
    create = command == "refine"
    require(
        command in ("refine", "target", "correct", "review", "verify", "export", "prepare", "author", "check-texts", "reproduce"),
        "Use the original project to replay or change the design",
    )
    if create:
        ensure_unlinked(path)
        require(not folder.exists() or not any(folder.iterdir()), "Use a new project to preserve the assessed version")
        request = read(path)
        require(
            set(request) == {"previous", "inputs", "rules"},
            "Select the earlier project, case inputs and reporting rules",
        )
        inputs = Path(request["inputs"])
        require(inputs.is_absolute(), "Use an absolute path to the previous input list")
        previous = Path(request["previous"])
    else:
        record = checked(marker)
        previous = Path(record["previous"])
        inputs = None
    seen = (capture or {}).get("parents", set()) | {project.resolve()}
    require(previous.is_absolute() and previous.resolve() not in seen, "Choose a separate earlier project")
    material = {"parents": seen}
    step = "reproduce" if create else "check-texts" if command == "check-texts" else "verify"
    parent = journal.execute(previous, step, path=path if step == "check-texts" else inputs, _capture=material)
    require(
        parent.get("exported")
        and parent.get("validation")
        and parent.get("current_code")
        and not parent.get("followup")
        and parent["reviewed_hash"] == parent["article_hash"]
        and parent["review"]
        and not parent["errors"],
        "Select an intact, reviewed validation manuscript",
    )
    reg = material["reg"]
    require(
        reg["question"] == research.read_project(project / "research.json")["question"],
        "Keep the same research question for a reporting revision",
    )
    prior = previous / "journal"
    same = dict(
        previous=str(previous),
        article=parent["article_hash"],
        supplement=parent["files"]["S1_File.json"],
        review=checked(prior / "review.json")["sha256"],
        lock=reg["plan"]["validation"]["lock"],
        locked=reg["validation_locked"],
        requests=parent.get("previous_requests", 0) + parent["requests"],
    )
    if create:
        require(parent["reproduction"]["observations_matched"], "Reproduce the source first")
        data = measure(inputs, request["rules"], reg, material["results"])
        require(request == read(path), "Changed reporting plan")
        # Only public, fingerprinted supplement files belong in the next distributable edition.
        payload = {}
        for group in (reg["plan"].get("exhibits", {}), material["results"].get("exploratory", {})):
            for name, expected in group.get("artifacts", {}).items():
                ensure_unlinked(prior / name)
                require(digest_file(prior / name) == expected, "Previous public artifact changed")
                payload[name] = (prior / name).read_bytes()
        folder.mkdir(exist_ok=True)
        for name, content in payload.items():
            write_atomic(folder / name, content, new=True)
        analysis.signed(marker, **same, reporting=data, recorded=datetime.now(timezone.utc).isoformat())
    record = checked(marker)
    require(all(record[key] == value for key, value in same.items()), "The assessed source or validation lock changed")
    for name in ("exhibits", "exploratory"):
        group = (reg["plan"] if name == "exhibits" else material["results"]).get(name)
        if group:
            import journal_exhibits

            journal_exhibits.artifacts(group, folder)
    material["origin"] = record
    return material


def measure(inputs, rules, reg, result):
    require(inputs.is_absolute() and inputs.is_file(), "Select the measurement input list")
    root = inputs.parent
    frozen = reg["plan"]["validation"]
    design = validation.inputs(root, frozen)
    data = reporting.measure(root, design, rules)
    validation.inputs(root, frozen)
    reporting.attach(result, data)
    return data


def apply(folder, reg, results, command, path, carried):
    """First manuscripts can bind their claims before review using the same rules."""
    file = folder / "reporting.json"
    ensure_unlinked(file)
    if carried:
        data = carried["origin"]["reporting"]
    else:
        if command == "refine":
            ensure_unlinked(path)
            config = read(path)
            require(
                "validation" in results
                and not results.get("followup")
                and set(config) == {"inputs", "rules"}
                and not any((folder / name).exists() for name in ("review.request.json", "correction.json", file.name)),
                "Set reporting rules once before the final local correction and assessment",
            )
            data = measure(Path(config["inputs"]), config["rules"], reg, results)
            analysis.signed(file, registration=reg["sha256"], reporting=data)
        if not file.exists():
            return results
        record = checked(file)
        require(record["registration"] == reg["sha256"], "Reporting rules belong to another study")
        data = record["reporting"]
    return reporting.attach(results, data)
