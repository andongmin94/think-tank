"""Freeze an external challenge before collecting its outcomes. Never put unit IDs in the article."""

from datetime import date, datetime, timezone
import re

from _publication_files import digest_file, ensure_unlinked
from autoresearch import digest
from events import read
from journal_values import require
import research
from study_replication import checked, resolve_source


def token(value):
    require(isinstance(value, str) and value.strip() and value.isprintable(), "Provide a nonempty label")
    return value.strip().casefold()


def day(value):
    result = date.fromisoformat(value)
    require(result.isoformat() == value, "Use YYYY-MM-DD dates")
    return result


def design(spec):
    require(
        set(spec)
        == {
            "cohorts",
            "methods",
            "pair",
            "events",
            "threshold",
            "minimum_events",
            "budget",
            "intervals",
            "prior_work",
            "decisions",
            "previous_article",
        },
        "Supply the panels, comparison rules, prior work and provenance",
    )
    methods, pair = spec["methods"], spec["pair"]
    require(
        isinstance(methods, dict)
        and 2 <= len(methods) <= 12
        and all(
            re.fullmatch("[A-Za-z][A-Za-z0-9]{0,19}", name) and type(k) is int and 1 <= k <= 48
            for name, k in methods.items()
        )
        and len(set(s.lower() for s in methods)) == len(methods)
        and len(pair) == len(set(pair)) == 2
        and methods[pair[0]] > 1
        and methods[pair[1]] == 1,
        "Compare a method with multiple settings to one fixed reference",
    )
    require(
        0 < spec["threshold"] < float("inf")
        and type(spec["minimum_events"]) is int
        and spec["minimum_events"] > 0
        and spec["events"]
        and len({token(v) for v in spec["events"]}) == len(spec["events"])
        and "other" not in map(token, spec["events"]),
        "Set a positive threshold and distinct event labels",
    )
    budget = spec["budget"]
    if budget is not None:
        require(
            set(budget) == {"limit", "unit", "candidate", "reduction"}
            and token(budget["unit"])
            and 0 < budget["limit"] < float("inf")
            and budget["candidate"] in methods
            and 0 <= budget["reduction"] < 1,
            "Check budget, competing methods and reduction target",
        )
    intervals = spec["intervals"]
    if intervals is not None:
        require(
            set(intervals) == {"pair", "width_allowance"}
            and 0 <= intervals["width_allowance"] < float("inf")
            and len(intervals["pair"]) == len(set(intervals["pair"])) == 2
            and all(re.fullmatch("[A-Za-z][A-Za-z0-9]{0,19}", s) for s in intervals["pair"]),
            "Name the two interval constructions and a maximum increase in width",
        )
    require(
        isinstance(spec["prior_work"], list)
        and all(re.fullmatch(r"10\.\d{4,9}/\S+", s) for s in spec["prior_work"])
        and len(set(map(token, spec["prior_work"]))) == len(spec["prior_work"]),
        "Record distinct identifiers for the closest full texts",
    )
    require(
        isinstance(spec["decisions"], list)
        and spec["decisions"]
        and all(15 <= len(token(s)) <= 3000 for s in spec["decisions"])
        and (spec["previous_article"] is None or re.fullmatch("[a-f0-9]{64}", spec["previous_article"])),
        "Describe the planned decisions and, if revising, the original article digest",
    )
    panels = spec["cohorts"]
    require(
        2 <= len(panels) <= 10
        and len({token(c["name"]) for c in panels}) == len(panels)
        and {"development", "external"} <= {c["role"] for c in panels},
        "Identify both development and external samples",
    )
    checked_panels = []
    for c in panels:
        require(
            set(c) == {"name", "role", "network", "start", "end", "units", "min_units", "min_rows", "intervals"}
            and c["role"] in {"development", "external", "temporal"}
            and re.fullmatch(r"[\w][\w .-]{0,59}", c["name"])
            and token(c["network"])
            and c["intervals"] in {"none", "derived", "observed"}
            and (intervals is not None or c["intervals"] == "none"),
            "Check panel names, roles and origin of intervals",
        )
        start, end = day(c["start"]), day(c["end"])
        ids = {token(v) for v in c["units"]}
        require(
            isinstance(c["units"], list)
            and start <= end
            and len(ids) == len(c["units"])
            and type(c["min_units"]) is int
            and 2 <= c["min_units"] <= len(ids)
            and type(c["min_rows"]) is int
            and 1 <= c["min_rows"] <= (end - start).days + 1,
            "Check the unique eligible unit IDs and the coverage rule",
        )
        checked_panels.append((c["role"], token(c["network"]), start, end, ids))
    for i, (role, network, start, end, ids) in enumerate(checked_panels):
        if role == "temporal":
            require(
                any(p[0] == "development" and network == p[1] for p in checked_panels),
                "A temporal check requires an existing network",
            )
        for j, (other, origin, a, b, units) in enumerate(checked_panels):
            if i == j or role == "development":
                continue
            if role == "external" and other == "external" and network == origin:
                require(ids.isdisjoint(units), "Do not split the same external units across samples")
                continue
            if other == "development" or role == "external":
                require(end < a or b < start, "Validation dates overlap an earlier source")
                if role == "external":
                    require(
                        network != origin and ids.isdisjoint(units),
                        "External validation needs a different network and disjoint units",
                    )
    require(
        not intervals or any(c["intervals"] != "none" for c in panels if c["role"] != "development"),
        "The interval comparison requires a validation sample",
    )
    return spec


def freeze(project, path):
    folder = project / "journal"
    folder.mkdir(exist_ok=True)
    record = folder / "validation-plan.json"
    for name in ("validation-plan.json", "protocol.json", "baseline.json", "observations.json"):
        ensure_unlinked(folder / name)
        require(not (folder / name).exists(), "Freeze validation in a new project before measurement")
    ensure_unlinked(path)
    q = research.read_project(project / "research.json")["question"]
    spec = design(read(path))
    from journal_analysis import signed

    signed(record, question=q, design_sha256=digest(spec), locked=datetime.now(timezone.utc).isoformat())
    return checked(record)


def binding(folder, question, spec):
    file = folder / "validation-plan.json"
    ensure_unlinked(file)
    if spec is None:
        require(not file.exists(), "Include the frozen validation in the measurement plan")
        return
    require(
        set(spec) == {"design_sha256", "lock", "files"}
        and set(spec["files"]) in ({"profiles"}, {"profiles", "intervals"}),
        "Specify the validation lock and input fingerprints",
    )
    stamp = checked(file)
    require(
        stamp["question"] == question
        and stamp["sha256"] == spec["lock"]
        and stamp["design_sha256"] == spec["design_sha256"],
        "Validation plan changed",
    )
    return stamp["locked"]


def inputs(root, spec):
    config = read(resolve_source(root, "validation.json"))
    require(digest(config) == spec["design_sha256"], "A prespecified validation rule changed")
    design(config)
    require(("intervals" in spec["files"]) == (config["intervals"] is not None), "Missing interval inputs")
    for key, signature in spec["files"].items():
        require(
            digest_file(resolve_source(root, key + ".csv")) == signature,
            "Validation observations differ from the registered input",
        )
    return config


def literature(config, works):
    lookup = {token(r["doi"]): r for r in works if r["doi"]}
    for doi in config["prior_work"]:
        doc = lookup.get(token(doi), {}).get("document", {})
        require(
            len(doc.get("page_hashes", [])) >= 3
            and len({p["page"] for p in doc.get("passages", []) if p["page"] > 1}) >= 2,
            "Inspect at least two body pages of each prespecified full text",
        )


def compare_texts(manifest, prior, works):
    """Anchor each comparison to inspected pages. The prose remains a human judgment."""
    decisions = manifest.get("comparisons", [])
    require(
        len(decisions) == len(prior) and {token(r["doi"]) for r in decisions} == set(map(token, prior)),
        "Explain how the study differs from every planned reference",
    )
    page_map = {token(w["doi"]): {r["page"] for r in w["document"]["passages"]} for w in works if w["doi"]}
    for r in decisions:
        require(
            set(r) == {"doi", "pages", "shared", "difference"}
            and len(r["pages"]) == len(set(r["pages"])) >= 2
            and all(type(p) is int and p > 1 and p in page_map[token(r["doi"])] for p in r["pages"])
            and all(16 <= len(token(r[key])) <= 600 for key in ("shared", "difference")),
            "Specify the common question, a concrete difference and two or more checked body locations",
        )


def display(result):
    """Small presentation packet. The portable supplement keeps the full arithmetic."""
    return {key: result[key] for key in ("samples", "reversals", "prior_work")}
