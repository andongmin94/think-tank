"""Bind claims to comparisons, nominal interval levels and all directional tests.

Only the coding of a previously written rule is supplied by the author.
Decisions are reconstructed from the matched cases, never from the manuscript.
"""

from collections import defaultdict
from math import isfinite
import re
from statistics import fmean

from journal_trials import decision, read_profiles, reversal
from journal_values import number, require, table

DECISIONS = "Decisions under the locked rules"
DIRECTIONS = "Directional decisions within matched cells"
SCOPE = "Reversals by comparator at the declared threshold"
MARK = "{{scope}}"


def interval_note(n):
    require(type(n) is int and n > 0, "Empty family of comparisons")
    if n == 1:
        normal = "Normal (pointwise) intervals have nominal 95% coverage."
    else:
        normal = (
            f"Normal intervals (Bonferroni adjusted across {n} sources) have nominal "
            f"{100 - 5 / n:g}% coverage per comparison and a 95% family target."
        )
    return normal + " Bootstrap intervals are pointwise 95% percentile ranges."


def options(spec, parameters, rules, events):
    first, ref = parameters["pair"]
    methods = parameters["methods"]
    require(set(spec) - {"link"} == {"variant", "anchor", "signs"}, "Name the alternative and the recorded prediction")
    variant, anchor, signs = spec["variant"], spec["anchor"], spec["signs"]
    require(
        variant in methods and variant not in (first, ref) and methods[variant] > 1,
        "Choose a distinct method with several fixed settings",
    )
    require(
        isinstance(signs, dict) and set(signs) == set(events) and signs and set(signs.values()) <= {"+", "-"},
        "Code the expected sign for every event, including failed predictions",
    )
    require(
        isinstance(anchor, str)
        and anchor.strip()
        and sum(r.count(anchor) for r in rules) == 1
        and all(re.search(r"(?<!\w)" + re.escape(x) + r"(?!\w)", anchor) for x in [first, ref, variant, *events]),
        "Quote the recorded passage naming both comparisons and every event",
    )
    return first, ref, variant


def measure(root, design, spec):
    """Use absolute error before averaging settings, then cases, then matching cells."""
    events = design["events"]
    first, ref, variant = options(spec, design, design["decisions"], events)
    result = []
    for sample, cases in read_profiles(root, design).items():
        cells = defaultdict(lambda: defaultdict(list))
        for (unit, _), (event, stratum, _, losses, _) in cases.items():
            if event != "Other":
                cells[unit, stratum][event].append(losses)
        matched = [g for g in cells.values() if all(e in g for e in events)]
        for method in (first, variant):
            for event in events:
                changes = [fmean(fmean(row[ref]) - fmean(row[method]) for row in g[event]) for g in matched]
                result.append(
                    [
                        sample,
                        method,
                        event,
                        len(changes),
                        sum(len(g[event]) for g in matched),
                        fmean(changes) if changes else None,
                    ]
                )
    return dict(spec=spec, matched=result)


def joined(names):
    return " and ".join(names) if len(names) < 3 else ", ".join(names[:-1]) + ", and " + names[-1]


def contrasts(v, variant):
    """A fixed comparator can change the answer even with the same cases and cutoff."""
    cfg = v["parameters"]
    first, ref = cfg["pair"]
    fixed = [ref] + sorted(k for k, n in cfg["methods"].items() if n == 1 and k != ref)
    by_outcome = defaultdict(list)
    rows = []
    for panel, raw in zip(v["samples"], v["evidence"], strict=True):
        name = panel["sample"]
        require(name == raw["sample"], "Comparison sample mismatch")
        enough = panel["units"] >= raw["minimum"] and panel["events"] >= cfg["minimum_events"]
        for method in (first, variant):
            a = raw["risk"][method]
            for other in fixed:
                b = raw["risk"][other]
                counts = [a["averaged"], min(a["fixed"]), max(a["fixed"]), b["averaged"]] if a else ["NA"] * 4
                rows.append([name, method, other, panel["events"], *counts, decision(enough, reversal(a, b))])
        if panel["role"] != "development":
            outcome = (
                None
                if not enough
                else tuple(other for other in fixed if reversal(raw["risk"][variant], raw["risk"][other]))
            )
            by_outcome[outcome].append(name)
    sentences, conclusions = [], []
    for outcomes, samples in by_outcome.items():
        where = joined(samples)
        if outcomes is None:
            sentence = f"In {where}, there were too few observations to evaluate {variant} against {ref}."
            sentences.append(sentence)
            conclusions.append(sentence)
            continue
        primary = ref in outcomes
        others = [k for k in fixed if k != ref and (k in outcomes) != primary]
        claim = "a strict reversal" if primary else "no strict reversal"
        alternate = "none" if primary else "one"
        suffix = f" and {alternate} against {joined(others)}" if others else ""
        sentences.append(f"In {where}, {variant} showed {claim} against {ref}{suffix}.")
        words = "reversed" if primary else "did not reverse"
        suffix = (
            f" It {'did not reverse' if primary else 'reversed'} for {variant} versus {joined(others)}."
            if others
            else ""
        )
        conclusions.append(f"In {where}, the ranking {words} for {variant} versus {ref}.{suffix}")
    return (
        " ".join(sentences),
        " ".join(conclusions),
        table(
            SCOPE,
            ["Sample", "Method", "Reference", "Events", "Mean first", "Min", "Max", "Reference count", "Reversal"],
            rows,
            f"At least {cfg['threshold']} in the units of the outcome. A strict reversal requires fewer large errors "
            "after averaging the losses first and more at every fixed setting. A tie fails. Comparisons beyond the "
            "primary pair are diagnostics.",
        ),
    )


def linked(link, tables, sample, method, event, value):
    """Check an optional study-specific main table by row selector and named column."""
    (t,) = (t for t in tables if t["title"] == link["table"])
    cols = t["columns"]
    labels = {cols[0]: sample, **link["where"]}
    require(cols[0] not in link["where"], "The sample label cannot be overridden")
    rows = [r for r in t["rows"] if all(r[cols.index(k)] == v for k, v in labels.items())]
    require(
        len(rows) == 1 and rows[0][cols.index(link["columns"][method][event])] == number(value),
        "Matched contrast disagrees with the selected manuscript cell",
    )


def tables(reporting, validation, rules, measurements, support):
    cfg = validation["parameters"]
    spec, matched = reporting["spec"], reporting["matched"]
    (diag,) = (t for t in support if t["title"] == "Matched sign diagnostics")
    events = list(dict.fromkeys(r[1] for r in diag["rows"]))
    first, ref, variant = options(spec, cfg, rules, events)
    methods = (first, variant)
    previous = {(r[0], r[1]): r[2:] for r in diag["rows"]}
    observed = {(s, m, e): (n, k, x) for s, m, e, n, k, x in matched}
    panels = validation["samples"]
    require(
        len(previous) == len(diag["rows"]) == len(panels) * len(events)
        and len(observed) == len(matched) == 2 * len(previous),
        "Missing or duplicate directional comparisons",
    )
    if link := spec.get("link"):
        columns = link["columns"]
        require(
            set(columns) == set(methods)
            and all(set(v) == set(events) for v in columns.values())
            and len({c for v in columns.values() for c in v.values()}) == 2 * len(events),
            "Map each prediction to its own table column",
        )
    main, detail = [], []
    for panel, raw in zip(panels, validation["evidence"], strict=True):
        name = panel["sample"]
        enough = panel["units"] >= raw["minimum"] and panel["events"] >= cfg["minimum_events"]
        statuses = []
        sizes = set()
        for method in methods:
            for event in events:
                n, k, x = observed[name, method, event]
                sizes.add(n)
                require(
                    type(n) is int
                    and type(k) is int
                    and 0 <= n <= k <= panel["events"]
                    and ((n == k == 0 and x is None) or n > 0 and isfinite(x))
                    and [str(n), str(k)] == previous[name, event][:2]
                    and (method != first or number(x) == previous[name, event][2]),
                    "Inconsistent matched cell counts or contrast",
                )
                if link:
                    linked(link, measurements, name, method, event, x)
                sign = spec["signs"][event]
                status = decision(enough and n > 0, x is not None and (x > 0 if sign == "+" else x < 0))
                if panel["role"] == "development":
                    status = "descriptive"
                statuses.append(status)
                detail.append([name, ref, method, event, sign, n, k, number(x), status])
        require(
            len(sizes) == 1 and sum(observed[name, first, e][1] for e in events) <= panel["events"],
            "Directional comparisons do not share the same eligible cells",
        )
        main.append([name, panel["reversal"], panel["budget"], panel["interval"], *statuses])
    labels = [f"{ref} minus {m} on {e} ({spec['signs'][e]})" for m in methods for e in events]
    summary = table(
        DECISIONS,
        ["Sample", "Reversal", "Budget", "Interval", *labels],
        main,
        "Signs refer to differences in absolute error. See the matched cells and counts in the next table. "
        "Development data are descriptive. Untested indicates inadequate support. Unused indicates no applicable rule.",
    )
    signs = table(
        DIRECTIONS,
        ["Sample", "First", "Subtract", "Event", "Expected", "Cells", "Cases", "Observed", "Decision"],
        detail,
        "First minus Subtract, with equal weight per eligible unit and stratum combination. "
        "A zero fails either strict sign. With no matched cells the comparison is untested. "
        "The sign coding links to the recorded rule and was added after measurement.",
    )
    statement, conclusion, comparisons = contrasts(validation, variant)
    view = dict(scope=statement, conclusion=conclusion, levels=interval_note(len(measurements[0]["rows"])))
    return view, [summary, signs, comparisons]


def replace(support, extra):
    (i,) = (i for i, t in enumerate(support) if t["title"] == DECISIONS)
    return support[:i] + extra + support[i + 1 :]


def attach(result, reporting):
    view, extra = tables(
        reporting, result["validation"], result["validation_rules"], result["tables"], result["supplement"]
    )
    support = result["supplement"]
    if result.get("reporting"):
        support = [t for t in support if t["title"] not in (DIRECTIONS, SCOPE)]
    return dict(result, reporting=reporting, report_view=view, supplement=replace(support, extra))


def verify(s1):
    v = s1["validation"]
    view, extra = tables(s1["reporting"], v, s1["validation_rules"], s1["measurements"], s1["support"])
    actual = [t for t in s1["support"] if t["title"] in {DECISIONS, DIRECTIONS, SCOPE}]
    require(actual == extra and s1["report_view"] == view, "Directional decisions or comparator scope changed")
    require(view["levels"] in s1["measurements"][0]["note"], "Incorrect interval family or marginal level")
    rows = extra[1]["rows"]
    return dict(
        directions=len(rows),
        failed=sum(r[-1] == "failed" for r in rows),
        untested=sum(r[-1] == "untested" for r in rows),
        comparisons=len(extra[2]["rows"]),
    )


def bind(prose, view):
    """Emit the two claims from the same verified comparisons, before the blind review."""
    updated = dict(prose)
    errors = []
    for key, value in prose.items():
        expected = key in ("implication", "conclusion")
        parts = [value] if isinstance(value, str) else value
        for part in parts:
            if part.count(MARK) != int(expected):
                errors.append(f"Use {MARK} once in implication and conclusion only. Check {key}.")
            for sentence in re.split(r"(?<=[.!?])\s+", part):
                if re.search(r"\breversal[s]?\b", sentence, re.I) and re.search(
                    r"\b(removed|eliminated|vanished|disappeared|abolished)\b", sentence, re.I
                ):
                    errors.append(f"Replace the unbound reversal claim in {key} with the scoped comparison or counts.")
        if expected:
            updated[key] = value.replace(MARK, view["scope" if key == "implication" else "conclusion"])
    return updated, list(dict.fromkeys(errors))
