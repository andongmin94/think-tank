"""Frozen raw-input adapters for a new analysis of a reproduced study."""
from importlib import import_module
from pathlib import Path

from _publication_files import digest_file, ensure_unlinked
from journal_values import require

MODULES = {
    "oscillators": ("journal_coupled", "_three_body"),
    "thresholds": ("journal_regret", "journal_transfer", "journal_thresholds", "journal_frontier"),
    "linkage": ("journal_gaps",),
    "measurements": ("journal_budget", "journal_curve", "journal_selection"),
}


CHALLENGES = {
    "thresholds": ("journal_scorers",),
    "measurements": ("journal_repeats",),
    "oscillators": ("journal_dilation", "journal_reference"),
    "linkage": ("journal_opportunity", "journal_variants"),
}


def validate(plan, parent):
    kind, extra = plan["kind"], plan["challenge"]
    require(kind == parent["protocol"]["kind"] and isinstance(extra, dict),
            "Attach the sensitivity design to the verified analysis")
    import_module(CHALLENGES[kind][0]).validate(plan["config"], extra, parent["inputs_sha256"])


def code(kind, extension=False):
    names = MODULES[kind] + (CHALLENGES[kind] if extension else ())
    return {name: digest_file(Path(__file__).with_name(name+".py")) for name in names}


def measure(plan, previous, paths, reproduced=None):
    kind = plan["kind"]
    method = import_module(MODULES[kind][0])
    cfg = plan["config"]
    names = method.inputs(cfg, previous)
    archived = {a["sha256"] for a in previous["archives"]} if kind == "linkage" else set()
    require(set(paths) >= set(names) and len(paths) == len(names)+len(archived),
            "Match the selected inputs to the design")
    files, hashes, stamps = {}, {}, {}
    for name, path in paths.items():
        f = Path(path)
        ensure_unlinked(f)
        require(f.is_absolute() and f.is_file() and f.name == name, "Use matching, absolute data file paths")
        stamps[name] = (f.stat().st_size, f.stat().st_mtime_ns)
        files[name] = f
        hashes[name] = digest_file(f)
        if names.get(name):
            require(hashes[name] == names[name], f"Data changed since the earlier study: {name}")
    require({v for k,v in hashes.items() if k not in names} == archived, "Changed source archives")
    if kind == "linkage":
        require([hashes[name] for p in cfg["panels"] for name in p["files"]] == previous["followup"]["inputs"],
                "Changed paired event assignment")
    if reproduced is not None:
        require("challenge" in plan and reproduced["inputs_sha256"] == hashes
                and reproduced["protocol"]["config"] == cfg and reproduced["baseline"] == previous
                and reproduced["protocol"]["kind"] == kind, "Changed reproduced study or input files")
        result = {k:v for k,v in reproduced["observations"].items() if k not in ("challenge", "ranks")}
    else:
        result = method.collect(cfg, previous, files)
    if "challenge" in plan:
        extra = plan["challenge"]
        adapter = import_module(CHALLENGES[kind][0])
        result["challenge"] = adapter.collect(cfg, extra, previous, files, result)
        if kind == "linkage":
            import journal_variants
            earlier = (reproduced or {}).get("additional",{}).get("variants",[])
            if earlier and all(len(row["variants"]) == extra["ranks"] for row in earlier):
                result["ranks"] = earlier
            else:
                result["ranks"] = journal_variants.collect(cfg,previous,result,paths,hashes,extra["ranks"])
    for name, f in files.items():
        require(stamps[name] == (f.stat().st_size, f.stat().st_mtime_ns), "Raw input changed during calculation")
    return dict(inputs=hashes, observations=result)
