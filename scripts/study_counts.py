"""Offline event supplement. No individual identifiers leave the reader."""
from collections import Counter
from datetime import date
import gzip
import hashlib
import math

from _publication_files import ensure_unlinked
from autoresearch import write_atomic
import _event_analysis as event
from _event_paper import prose
from _study_history import describe, later_groups
from _study_paper import precise, rate
from _study_stats import DRAWS, SEED


def key_changes(folder, plan, source, src):
    """The paired state tables alone cannot distinguish two keys with the same history."""
    _, split, end = [date.fromisoformat(x).isoformat().encode() for x in plan["data"]["boundaries"]]
    people = {}
    for filename in source["files"]:
        path = folder / filename
        ensure_unlinked(path)
        before = path.stat()
        with (gzip.open if path.suffix == ".gz" else open)(path, "rb") as stream:
            next(stream)
            for line in stream:
                day = line[:10]
                if day >= end:
                    break
                _, user, key = line.rstrip(b"\r\n").rsplit(b",", 2)
                if not user or not key:
                    continue
                record = people.get(user)
                if record is None:
                    cohort = int(day >= split)
                    people[user] = [cohort, cohort, key, None, False]
                elif record[2] != key:
                    if record[3] is None:
                        record[3] = hashlib.sha256(user + b"|" + record[2]).digest()
                    rank = hashlib.sha256(user + b"|" + key).digest()
                    if rank < record[3]:
                        record[1:] = int(day >= split), key, rank, True
            else:
                day = b""
        if path.stat().st_mtime_ns != before.st_mtime_ns or path.stat().st_size != before.st_size:
            raise ValueError("Input changed while checking key selections")
        if day >= end:
            break
    # A first key is replaced exactly when its digest is beaten at least once.
    movement = Counter((a, b) for a, b, _, _, _ in people.values())
    if (movement != Counter({(a, b): n for a, b, n in src["migration"]})
            or sum(row[3] is not None for row in people.values()) != src["multiple"]):
        raise ValueError("Independent key scan disagrees with the recorded group counts")
    return Counter((a, b, replaced) for a, b, _, _, replaced in people.values())


def cells(label, days, counts, expected):
    if event.optional(counts) != expected:
        raise ValueError("Rate denominators do not reproduce the recorded contrast")
    lines = [f"### {label} · C = {precise(expected)} pp", "",
             "| Day | Rule | A high | A low | B high | B low |",
             "|---:|:---|---:|---:|---:|---:|"]
    for index, day in enumerate(days):
        groups = event.marginal(counts, bool(index))
        for pre, name in enumerate(("Full", "Pre")):
            rates = [f"{k}/{n}" if n else "0/0 (NA)" for group in groups for k, n in event.cells(group, pre)]
            lines.append(f"| {day} | {name} | " + " | ".join(rates) + " |")
    return "\n".join(lines)


def render(obs, results, folder):
    plan = obs["plan"]
    if "history" not in plan:
        raise ValueError("A history comparison is required for the count supplement")
    data = plan["data"]
    start, split, end = plan["history"]["boundaries"]
    days = data["days"]
    lines = ["# Supplementary counts for record linkage and entry history", prose(obs["question"]),
             f"Each cell gives units with an outcome over eligible units. Full counts every "
             f"{prose(data['view'])} event. Pre counts only events strictly before the first "
             f"{prose(data['purchase'])} event. High requires at least {data['thresholds'][0]} events. "
             "For each rule take high minus low in percentage points, then B minus A. "
             "Subtract Full from Pre, then subtract the short-horizon difference from the long-horizon "
             "difference to obtain C. Use the fractions before rounding.",
             f"The post hoc restart uses the same records. Its A interval begins {start}, B begins {split} "
             f"and B ends before {end}. The screen removes IDs active in the preceding "
             f"{plan['history']['lookback_days']} days. A 1 to 4 transition starts with an outcome below "
             f"the threshold and reaches the threshold after that outcome, from day {days[0]} inclusive "
             f"to day {days[1]} exclusive. This separate local supplement is outside the reviewed text.",
             f"Observation digest \x60{obs['sha256']}\x60"]
    for cfg, src, result in zip(data["sources"], obs["sources"], results, strict=True):
        history = result["history"]
        changes = key_changes(folder, plan, cfg, src)
        lines += ["## " + prose(cfg["label"]), "### Earliest to digest-selected key",
                  "| Earliest cohort | Same key | Different key in same cohort | Different cohort |\n"
                  "|:---|---:|---:|---:|\n" + "\n".join(
                      f"| {label} | {changes[i,i,False]} | {changes[i,i,True]} | {changes[i,1-i,True]} |"
                      for i, label in enumerate(("A", "B")))]
        active, clean = later_groups(src)
        lines += ["### Exclusions at restart",
                  "| Cohort | Entered | Excluded | Excluded share | Excluded 1 to 4 |\n|:---|---:|---:|---:|---:|"]
        for i, label in enumerate(("A", "B")):
            n = history["restarted"]["groups"][i]
            excluded = n-history["screened"]["groups"][i]
            if (sum(v for (m, _, _), v in active.items() if m == i) != excluded
                    or history["restarted"]["buyers"][i]-history["screened"]["buyers"][i] != active[i, 1, 4]):
                raise ValueError("Prior activity exclusions do not reconcile")
            lines[-1] += f"\n| {label} | {n} | {excluded} | {rate(excluded,n,True)} | {active[i,1,4]} |"
        lines.append(cells("Original keys", days, event.table(src["selected"][0]), result["estimate"]))
        for period, rows in zip(history["periods"], src["episodes"], strict=True):
            counts = Counter()
            for m, _, _, a, b, n in rows:
                counts[m, a, b] += n
            lines.append(cells(f"Inactivity limit of {period['minutes']} minutes", days, counts, period["estimate"]))
        lines.append(cells("All restarted IDs", days, active + clean, history["restarted"]["estimate"]))
        lines.append(cells("Screened restarted IDs", days, clean, history["screened"]["estimate"]))
    return "\n\n".join(lines) + "\n"


def matrix(label, days, counts, expected):
    summary = describe(counts)
    if any(summary[k] != expected[k] for k in ("groups", "changes", "estimate")):
        raise ValueError("Transition matrix disagrees with the reported comparison")
    lines = [f"### {label} · days {days[0]} and {days[1]} · C = {precise(summary['estimate'])} pp",
             "", "| Group | From | To 0 | To 1 | To 2 | To 3 | To 4 | Total |",
             "|:---|---:|---:|---:|---:|---:|---:|---:|"]
    for m, group in enumerate("AB"):
        for a in range(5):
            row = [counts[m, a, b] for b in range(5)]
            lines.append(f"| {group} | {a} | " + " | ".join(map(str, row)) + f" | {sum(row)} |")
    return "\n".join(lines)


def binomial_bounds(k, n):
    """Invert two exact binomial tails at 0.0125 each for a 97.5% marginal interval."""
    if not 0 <= k <= n or n == 0:
        raise ValueError("Expected a nonempty risk set")

    def tail(j, p):
        # Start on the side away from the mode so terms only get smaller.
        mass = math.exp(math.lgamma(n+1) - math.lgamma(j+1) - math.lgamma(n-j+1)
                        + j*math.log(p) + (n-j)*math.log1p(-p))
        total = mass
        while j:
            mass *= j*(1-p)/((n-j+1)*p)
            if total + mass == total:
                break
            total += mass
            j -= 1
        return total

    def solve(j, target):
        lo, hi = 0., 1.
        for _ in range(52):
            p = (lo+hi)/2
            cdf = tail(j,p) if j <= n*p else 1 - tail(n-j-1,1-p)
            if cdf > target:
                lo = p
            else:
                hi = p
        return (lo+hi)/2

    return (solve(k-1, .9875) if k else 0., solve(k, .0125) if k < n else 1.)


def crossing_check(extra):
    raw = extra["row"]["original"]
    a, b = raw["buyers"]
    n, m = raw["at_risk"]
    if not n or not m:
        return None
    la, ua = binomial_bounds(a,n)
    lb, ub = binomial_bounds(b,m)
    changes = []
    for group, da, db in (("A", -1, 0), ("A", 1, 0), ("B", 0, -1), ("B", 0, 1)):
        if 0 <= a+da <= n and 0 <= b+db <= m:
            changes.append((group, da+db, 100*((a+da)/n-(b+db)/m), (a+da)*m > (b+db)*n))
    return dict(difference=100*(a/n-b/m), bounds=(100*(la-ub),100*(ua-lb)), changes=changes,
                met=a*m > b*n)


def additional_checks(extra, *, embedded=False):
    check = crossing_check(extra)
    if not check:
        return ["A transition-rate comparison requires two nonempty risk sets."]
    lo, hi = check["bounds"]
    lines = ["### Uncertainty and event influence" if embedded else "## Supplementary check outside the reviewed manuscript",
             "For the additional entrants we compare state 1 to 4 transitions conditional on starting "
             "in state 1. The following analysis is exploratory. It assumes independent Bernoulli units "
             "within each cohort, conditional on the denominators.",
             f"The observed A minus B difference was {precise(check['difference'])} percentage points. "
             f"A conservative 95% interval runs from {precise(lo)} to {precise(hi)} percentage points. "
             "We inverted binomial tails for 97.5% Clopper–Pearson limits in each cohort and subtracted "
             "opposite endpoints. Bonferroni coverage concerns this one difference only.",
             "Change one transition classification at a time, keeping each risk set fixed. "
             "These hypothetical edits do not change the observed records.",
             "| Cohort | Count change | A minus B (pp) | A higher |\n|:---|---:|---:|:---|"]
    for group, delta, diff, met in check["changes"]:
        lines[-1] += f"\n| {group} | {delta:+d} | {precise(diff)} | {'Yes' if met else 'No'} |"
    lines.append("A separate deletion check removes one observed crossing ID from both linkage rules. "
                 "The last column gives limited minus unrestricted absolute C in percentage points. "
                 "The case count is the number of equivalent single-ID deletions for the row.")
    table = ["| Group | Limited states | Cases | A minus B (pp) | Change in absolute C |",
             "|:---|:---|---:|---:|---:|"]
    for m, a, b, x, y, n in extra["pairs"]:
        if (a,b) != (1,4):
            continue
        full, limited = [event.table(extra["row"][tag]["counts"]) for tag in ("original","restricted")]
        full[m,a,b] -= 1
        limited[m,x,y] -= 1
        result = describe(+full)
        ka, kb = result["buyers"]
        na, nb = result["at_risk"]
        diff = 100*(ka/na-kb/nb) if na and nb else None
        f, g = result["estimate"], event.optional(+limited)
        delta = abs(g)-abs(f) if f is not None and g is not None else None
        table.append(f"| {'AB'[m]} | {x} to {y} | {n} | {precise(diff)} | {precise(delta)} |")
    if len(table)>2:
        lines.append("\n".join(table))
    lines.extend(["The absolute value is nonsmooth at zero. A negative percentile range for the change in "
                  "absolute C cannot by itself establish attenuation in a population. A few crossings can "
                  "make the bootstrap distribution a poor approximation.",
                  "[Exact binomial limits](https://www.itl.nist.gov/div898/software/dataplot/refman2/auxillar/exacbici.htm) "
                  "and [Bonferroni coverage](https://www.itl.nist.gov/div898/handbook/prc/section4/prc473.htm)."])
    return lines


def transitions(obs, rows, *, embedded=False):
    validation = obs["validation"]
    data = obs["plan"]["data"]
    if obs["plan"]["design"] != "events":
        raise ValueError("Transition tables require event data")
    lines = ["# Paired state counts by cohort", prose(obs["question"]),
             "Rows give the earlier state and columns the later state of the same selected key. "
             "Counts include unchanged units and empty cells. A and B are entry cohorts. "
             f"High means at least {data['thresholds'][0]} recorded {prose(data['view'])} events. "
             f"The outcome is {prose(data['purchase'])}. States 0 and 1 are low without and with an outcome. "
             "State 2 is high without an outcome. In states 3 and 4 both occur. The threshold precedes "
             "the outcome in 3 and is reached at or after it in 4. A gap truncates both event streams.",
             "Take column or row totals for a given horizon. Under Full, high contains states 2, 3, 4. "
             "Under Pre, move state 4 to low. States 1, 3, 4 count as outcomes. Within each rule take "
             "the high minus low outcome rates, then B minus A. Subtract Full from Pre and finally take "
             "the longer minus the shorter horizon in percentage points.",
             f"Local registration digest: `{validation['digest']}`."]
    extra = validation.get("extension")
    if embedded:
        lines = ["## Appendix. Paired state counts by cohort", *lines[2:-1]]
    elif extra:
        lines.append(f"Later entry plan digest: `{extra['digest']}`.")
        lines.extend(additional_checks(extra))
    if "history" in obs["plan"]:
        lines += ["## Overlapping restart",
                  "All is the cellwise sum of retained and excluded units. For the paired screening check "
                  "resample the joint state pair and retention flag together within each original restart "
                  "cohort. Compute retained C minus all C in each draw. Do not sample the nested groups "
                  "independently. These counts concern the overlapping restart only."]
        for src, result in zip(obs["sources"], rows, strict=True):
            removed, kept = later_groups(src)
            name = prose(result["label"])
            for tag, cells_, expected in (("All", removed+kept, result["history"]["restarted"]),
                                          ("Retained", kept, result["history"]["screened"]),
                                          ("Excluded", removed, describe(removed))):
                lines.append(matrix(f"{name} · {tag}", data["days"], cells_, expected))
    lines += ["## Disjoint follow-up",
              "The two linkage rules use the same keys. The reported follow-up percentile ranges use "
              "only the unrestricted state pairs, sampled within cohort. Changed horizons are secondary. "
              "The separate tables cannot reconstruct cross-rule dependence for a new paired comparison."]
    for result in validation["results"] + ([extra["row"]] if extra else []):
        name = prose(result["label"]) + (" · secondary" if result["secondary"] else "")
        if extra and result is extra["row"]:
            lines.append("## Later entrants in existing files" if extra["mode"] == "archive"
                         else "## Later entrants in new files")
        for tag, case in (("Full linkage", "original"), ("Gap limit", "restricted")):
            r = result[case]
            lines.append(matrix(f"{name} · {tag}", result["days"], event.table(r["counts"]), r))
    if extra:
        lines.append("### Joint transitions for the additional cohort comparison")
        lines.append("Each row links both states of a key under full linkage to its states under the gap "
                     "limit. Only positive counts are shown. For paired resampling within each cohort, "
                     "sort by the four state columns from left to right and draw whole rows with probability "
                     "proportional to the count. The sample size is the sum of counts in the cohort.")
        table = ["| Group | Full start | Full end | Limited start | Limited end | IDs |",
                 "|:---|---:|---:|---:|---:|---:|"]
        for m, a, b, x, y, n in extra["pairs"]:
            table.append(f"| {'AB'[m]} | {a} | {b} | {x} | {y} | {n} |")
        lines.append("\n".join(table))
    lines.append(f"Replay settings for reported resampling ranges. Use {DRAWS:,} draws with seed {SEED} "
                 "reset per analysis. Use the sorted positive cells in A then B, ordered by short state, "
                 "long state and, where applicable, retention flag (excluded first). See "
                 "`_study_stats.resample` for sequential binomial draws and percentile ranks. "
                 + ("The matrices and main estimates use the same paired observations." if extra else
                    "This supplement was calculated separately from the manuscript."))
    return "\n\n".join(lines) + "\n"


def export(project, obs, rows, plan_path):
    target = project / "study" / "counts.md"
    ensure_unlinked(target)
    if target.exists():
        raise ValueError("The count supplement already exists")
    text = transitions(obs, rows) if "validation" in obs else render(obs, rows, plan_path.parent)
    write_atomic(target, text.encode("utf-8"), new=True)
