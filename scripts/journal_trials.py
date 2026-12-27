"""Compare record-level predictions at fixed settings before reducing the losses.

Columns describe estimates for one case. Never trust a user-supplied winner,
coverage percentage or ranking. Suppress all local unit keys in the result.
"""

from collections import Counter, defaultdict
import csv
import gzip
from math import ceil, isclose, isfinite
from statistics import fmean

from journal_validation import day, token
from journal_values import require, number, table
from study_replication import resolve_source


def rows(path, columns):
    opener = gzip.open if path.suffix == ".gz" else open
    with opener(path, "rt", encoding="utf-8-sig", newline="") as stream:
        data = csv.DictReader(stream, strict=True)
        require(
            data.fieldnames
            and len(set(data.fieldnames)) == len(data.fieldnames)
            and set(columns) <= set(data.fieldnames),
            "Missing or duplicate validation columns",
        )
        for r in data:
            require(None not in r and None not in r.values(), "Invalid validation row width")
            yield r


def value(s):
    x = float(s)
    require(isfinite(x), "Use finite predictions, costs and bounds")
    return x


def by_unit(pairs):
    bins = defaultdict(list)
    for key, x in pairs:
        bins[key].append(x)
    return fmean(fmean(g) for g in bins.values()) if bins else None


def decision(evaluable, met):
    return ("met" if met else "failed") if evaluable else "untested"


def tail(cases, threshold):
    if not cases:
        return None
    settings = list(zip(*(v for _, v in cases), strict=True))
    counts = [sum(loss >= threshold for loss in setting) for setting in settings]
    rates = [by_unit((u, int(e[i] >= threshold)) for u, e in cases) for i in range(len(counts))]
    daily = [(u, fmean(v)) for u, v in cases]
    return dict(
        averaged=sum(v >= threshold for u, v in daily),
        fixed=counts,
        rates=rates,
        rate=by_unit((u, int(v >= threshold)) for u, v in daily),
        p90=[sorted(v)[ceil(0.9 * len(v)) - 1] for v in settings],
        pooled_p90=sorted(v for _, v in daily)[ceil(0.9 * len(daily)) - 1],
    )


def reversal(a, b):
    """Simultaneous strict order change. A tie is never a reversal."""
    if not a or not b:
        return False
    return a["averaged"] < b["averaged"] and min(a["fixed"]) > max(b["fixed"])


def read_profiles(root, spec):
    keys = ["source", "unit", "day", "event", "stratum", "target"]
    for name, n in spec["methods"].items():
        keys.extend(f"{name}_{i + 1}" for i in range(n))
        if spec["budget"]:
            keys.append(name + "_cost")
    panels = {p["name"]: p for p in spec["cohorts"]}
    allowed = {name: set(p["units"]) for name, p in panels.items()}
    by_panel = {name: {} for name in panels}
    for row in rows(resolve_source(root, "profiles.csv"), keys):
        label, u, t = row["source"], row["unit"], row["day"]
        require(label in panels and u in allowed[label], "Unit or panel outside the frozen sample")
        panel = panels[label]
        require(
            day(t) and panel["start"] <= t <= panel["end"] and (u, t) not in by_panel[label],
            "Duplicate case or observation outside the planned dates",
        )
        event = row["event"]
        require(
            event == "Other" or event in spec["events"] and token(row["stratum"]),
            "Mark the event and its matching stratum",
        )
        target = value(row["target"])
        losses = {}
        costs = {}
        for name, k in spec["methods"].items():
            losses[name] = tuple(abs(value(row[f"{name}_{i + 1}"]) - target) for i in range(k))
            require(all(isfinite(x) for x in losses[name]), "Unrepresentable loss")
            if budget := spec["budget"]:
                cost = value(row[name + "_cost"])
                require(0 < cost <= budget["limit"], "A method is over budget or its cost is absent")
                costs[name] = cost
        by_panel[label][(u, t)] = (event, row["stratum"], target, losses, costs)
    return by_panel


def match_measurements(root, panel, primary, fields, pair):
    """Pair every arm and date, not just means (permuting outcomes must fail)."""
    need = {(u, t, name): fmean(r[3][name]) for (u, t), r in panel.items() for name in pair}
    for name in primary["files"]:
        cols = [fields[k] for k in ("unit", "group", "value")] + ["day"]
        for row in rows(resolve_source(root, name), cols):
            u, g, v, t = (row[k] for k in cols)
            require(
                (u, t, g) in need and isclose(need.pop((u, t, g)), value(v), rel_tol=1e-12, abs_tol=1e-12),
                "Predictions do not reproduce each matched measurement",
            )
    require(not need, "Missing measurements for validation cases")


def read_intervals(root, spec, profiles):
    data = defaultdict(dict)
    if spec["intervals"] is None:
        return data
    a, b = spec["intervals"]["pair"]
    keys = ["source", "unit", "day", "target", a + "_lo", a + "_hi", b + "_lo", b + "_hi"]
    requested = {c["name"] for c in spec["cohorts"] if c["intervals"] != "none"}
    for row in rows(resolve_source(root, "intervals.csv"), keys):
        label = row["source"]
        key = row["unit"], row["day"]
        require(
            label in requested and key in profiles[label] and key not in data[label],
            "Unknown, repeated or unpaired interval",
        )
        y, lo, hi, x, z = (value(row[k]) for k in keys[3:])
        require(
            y == profiles[label][key][2] and lo <= hi and x <= z,
            "Intervals must be ordered and refer to the original outcome",
        )
        parts = [row.get(k, "") for k in ("base", "part1", "part2", "both")]
        require(all(parts) or not any(parts), "A component comparison requires all four estimates")
        if all(parts):
            require(isclose(value(parts[-1]), (lo + hi) / 2), "Component substitution does not reproduce interval A")
        data[label][key] = (y, lo, hi, x, z, tuple(map(value, parts)) if all(parts) else ())
    return data


def intervals(panel, cfg, interval_data, supported):
    n = len(interval_data)
    units = len({u for u, _ in interval_data})
    inside, errors, widths = [], [], []
    for i in (1, 3):
        inside.append(sum(v[0] < v[i] or v[0] > v[i + 1] for v in interval_data.values()))
        errors.append(by_unit((u, abs((v[i] + v[i + 1]) / 2 - v[0])) for (u, _), v in interval_data.items()))
        widths.append(by_unit((u, v[i + 1] - v[i]) for (u, _), v in interval_data.items()))
    met = bool(
        n and inside[1] < inside[0] and errors[1] < errors[0] and widths[1] - widths[0] <= cfg["width_allowance"]
    )
    result = decision(supported and units >= panel["min_units"], met)
    return (
        [panel["name"], n, *inside, *map(number, errors), *map(number, widths)],
        result,
        units,
        dict(used=n, units=units, missed=inside, errors=errors, widths=widths),
    )


def assess(root, cfg, spec):
    fields = cfg["data"]
    methods = spec["methods"]
    first, second = spec["pair"]
    require(
        cfg["design"] == "paired"
        and fields["groups"] == spec["pair"]
        and [c["name"] for c in spec["cohorts"]] == [s["label"] for s in fields["sources"]],
        "Use the registered paired conditions in panel order",
    )
    profiles = read_profiles(root, spec)
    ranges = read_intervals(root, spec, profiles)
    samples, extremes, competing, bounds, displays = [], [], [], [], []
    detail, changes, matched, ranking, components = [], [], [], [], []
    evidence, fixed_means, best_settings = [], [], []
    for panel, src in zip(spec["cohorts"], fields["sources"], strict=True):
        name, role = panel["name"], panel["role"]
        cases = profiles[name]
        match_measurements(root, cases, src, fields, spec["pair"])
        sizes = Counter(u for u, _ in cases)
        require(sizes and min(sizes.values()) >= panel["min_rows"], "A retained unit violates the coverage rule")
        n = sum(row[0] != "Other" for row in cases.values())
        supported = len(sizes) >= panel["min_units"] and n >= spec["minimum_events"]
        rates, maes, peak, setting_errors = {}, {}, {}, {}
        for method in methods:
            means = [(u, fmean(row[3][method])) for (u, _), row in cases.items()]
            maes[method] = by_unit(means)
            selected = [(u, row[3][method]) for (u, _), row in cases.items() if row[0] != "Other"]
            summary = tail(selected, spec["threshold"])
            rates[method] = summary
            per_setting = []
            for i in range(methods[method]):
                overall = by_unit((u, r[3][method][i]) for (u, _), r in cases.items())
                on_events = by_unit((u, v[i]) for u, v in selected)
                per_setting.append([overall, on_events])
                fixed_means.append([name, method, i + 1, number(overall), number(on_events)])
            setting_errors[method] = per_setting
            cost = max(row[4][method] for row in cases.values()) if spec["budget"] else None
            peak[method] = cost
            ranking.append(
                [name, method, number(maes[method]), number(by_unit((u, fmean(v)) for u, v in selected)), number(cost)]
            )
            if summary:
                for i, count in enumerate(summary["fixed"]):
                    detail.append(
                        [
                            name,
                            method,
                            i + 1,
                            n,
                            summary["averaged"],
                            count,
                            number(100 * summary["rate"]),
                            number(100 * summary["rates"][i]),
                            number(summary["pooled_p90"]),
                            number(summary["p90"][i]),
                        ]
                    )
        for left in methods:
            for right in methods:
                if left != right and reversal(rates[left], rates[right]):
                    changes.append(
                        [
                            name,
                            left,
                            right,
                            rates[left]["averaged"],
                            max(rates[right]["fixed"]),
                            min(rates[left]["fixed"]),
                            rates[right]["averaged"],
                        ]
                    )
        a, b = rates[first], rates[second]
        flips = reversal(a, b)
        tail_status = decision(supported, flips)
        extremes.append(
            [
                name,
                n,
                a["averaged"] if a else "NA",
                min(a["fixed"]) if a else "NA",
                max(a["fixed"]) if a else "NA",
                b["averaged"] if b else "NA",
            ]
        )
        budget_status = interval_status = "unused"
        if budget := spec["budget"]:
            selected = budget["candidate"]
            best = min((m for m in methods if m != selected), key=maes.get)
            rel = 1 - maes[selected] / maes[best] if maes[best] > 0 else None
            budget_status = decision(
                supported and rel is not None,
                rel is not None and maes[selected] < maes[best] and rel >= budget["reduction"],
            )
            competing.append(
                [name, best, number(maes[best]), number(maes[selected]), number(None if rel is None else 100 * rel)]
            )
            floor, method, index = min(
                (err, key, i + 1)
                for key, settings in setting_errors.items()
                if key != selected
                for i, (err, _) in enumerate(settings)
            )
            best_settings.append(
                [name, method, index, number(floor), number(maes[selected]), number(maes[selected] - floor)]
            )
        cells = defaultdict(lambda: defaultdict(list))
        for (u, _), (kind, stratum, _, losses, _) in cases.items():
            if kind != "Other":
                cells[u, stratum][kind].append(fmean(losses[second]) - fmean(losses[first]))
        for event in spec["events"]:
            pairs = [g[event] for g in cells.values() if all(e in g for e in spec["events"])]
            matched.append(
                [name, event, len(pairs), sum(map(len, pairs)), number(fmean(map(fmean, pairs)) if pairs else None)]
            )
        k = 0
        comparison = None
        if panel["intervals"] != "none":
            row, interval_status, k, comparison = intervals(panel, spec["intervals"], ranges[name], supported)
            bounds.append(row)
            common = [(u, r[0], r[5]) for (u, _), r in ranges[name].items() if r[5]]
            if common:
                errors = [by_unit((u, abs(v[i] - y)) for u, y, v in common) for i in range(4)]
                components.append([name, len(common), *map(number, errors)])
        samples.append(
            [name, role, len(panel["units"]), len(sizes), len(cases), n, panel["intervals"], k, len(ranges[name])]
        )
        evidence.append(
            dict(
                sample=name,
                minimum=panel["min_units"],
                start=panel["start"],
                end=panel["end"],
                costs=peak,
                mae=maes,
                setting_errors=setting_errors,
                risk=rates,
                comparison=comparison,
            )
        )
        displays.append(
            dict(
                sample=name,
                role=role,
                network=panel["network"],
                units=len(sizes),
                cases=len(cases),
                events=n,
                interval_source=panel["intervals"],
                reversal=tail_status,
                budget=budget_status,
                interval=interval_status,
            )
        )
    threshold = number(spec["threshold"])
    tables = [
        table(
            "Large errors after averaging and at fixed settings",
            ["Sample", "Events", "Mean first", "Min", "Max", "Fixed"],
            extremes,
            f"Counts of absolute errors at least {threshold} on event cases. Mean first averages the losses of {first} "
            f"for a case before applying the cutoff. Min and Max are the extreme counts across fixed settings. Fixed uses {second}.",
        )
    ]
    if competing:
        budget = spec["budget"]
        tables.append(
            table(
                "Strongest alternative within the declared budget",
                ["Sample", "Rival", "Rival MAE", budget["candidate"], "Gain"],
                competing,
                f"The rival minimizes mean absolute error among other methods with at most {budget['limit']} {budget['unit']} "
                "per case. Gain is the percentage reduction from the rival. Units receive equal weight.",
            )
        )
    if bounds:
        old, new = spec["intervals"]["pair"]
        tables.append(
            table(
                "Coverage and accuracy on common cases",
                ["Sample", "Used", "Out A", "Out B", "MAE A", "MAE B", "Width A", "Width B"],
                bounds,
                f"A uses {old} and B uses {new}. Out counts targets beyond either endpoint. Midpoint absolute errors "
                "and widths are averaged first within unit and then across units.",
            )
        )
    if components:
        tables.append(
            table(
                "Replacing components separately on common cases",
                ["Sample", "Cases", "Base", "First", "Second", "Both"],
                components,
                "Unit-weighted mean absolute error. Both replaces both components. Cases with any infeasible combination are excluded.",
            )
        )
    supplement = [
        table(
            "Mean absolute errors by fixed setting",
            ["Sample", "Method", "Setting", "Overall", "Events"],
            fixed_means,
            "Settings are numbered within method in input order. Both means weight contributing units equally. "
            "Overall uses all cases. Events restricts each unit to the event cases.",
        ),
        table(
            "Validation sample coverage",
            ["Sample", "Role", "Listed", "Used", "Cases", "Events", "Bounds", "Units B", "Cases B"],
            samples,
            "Bounds gives the origin of the intervals. The last two columns count units and cases used in both interval rules.",
        ),
        table(
            "Fixed setting diagnostics",
            ["Sample", "Method", "Setting", "Events", "First", "Fixed", "First %", "Fixed %", "P90 first", "P90 fixed"],
            detail or [["NA"] * 10],
            "First averages losses before evaluation. Fixed uses a single setting. Counts pool all event cases. "
            "Percentages average the within-unit rates. The 90th percentiles use pooled nearest ranks.",
        ),
        table(
            "Cost and error by method",
            ["Sample", "Method", "Overall", "Events", "Peak cost"],
            ranking,
            "Mean absolute errors give each unit equal weight. Peak cost is the largest per-case cost reported in the inputs.",
        ),
        table(
            "Matched sign diagnostics",
            ["Sample", "Event", "Cells", "Cases", "Change"],
            matched,
            f"Equal weights for unit and stratum combinations with every event category. Change is {second} minus {first} absolute error.",
        ),
    ]
    supplement.append(
        table(
            "Decisions under the locked rules",
            ["Sample", "Reversal", "Budget", "Interval"],
            [[x["sample"], x["reversal"], x["budget"], x["interval"]] for x in displays],
            "Development outcomes describe prior data. Untested indicates an insufficient comparison. Unused means the rule was inapplicable.",
        )
    )
    if best_settings:
        supplement.append(
            table(
                "Best single setting among alternatives",
                ["Sample", "Rival", "Setting", "Rival MAE", spec["budget"]["candidate"], "Change"],
                best_settings,
                "Exploratory minimum of the unit-weighted errors over all competing methods and their fixed settings. "
                "Change is the candidate mean minus this minimum. The locked decision uses setting-averaged losses.",
            )
        )
    if changes:
        supplement.append(
            table(
                "All strict tail reversals",
                ["Sample", "Left", "Right", "Avg L", "Max R", "Min L", "Avg R"],
                changes,
                "Left has fewer large errors with averaging first and more at every fixed setting. All pairs were screened.",
            )
        )
    parameters = {k: spec[k] for k in ("pair", "budget", "intervals", "threshold", "minimum_events", "methods")}
    return dict(
        tables=tables,
        supplement=supplement,
        samples=displays,
        evidence=evidence,
        parameters=parameters,
        reversals=len(changes),
        note=spec["decisions"],
        prior_work=spec["prior_work"],
    )


def report(data):
    return {k: data[k] for k in ("samples", "reversals", "prior_work", "parameters", "evidence")}


def attach(result, data):
    result["tables"].extend(data["tables"])
    result["supplement"].extend(data["supplement"])
    result["validation"] = report(data)
    result["validation_rules"] = data["note"]
    for s in data["samples"]:
        result["audit"].append(
            f"{s['sample']} · {s['role']} · 조건별 역전 {s['reversal']} · 비용 {s['budget']} · 구간 {s['interval']}"
        )
    result["checks"].append(
        "The validation design was fixed locally. Distinct external origins, declared unit identifiers and dates "
        "were checked against the development panels. This cannot exclude dependence between different units. "
        "Losses were reconstructed for both conditions on every case. Reported costs were checked against the cap "
        "where supplied. The application cannot establish acquisition order or verify a physical device."
    )
