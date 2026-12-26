"""Shared manuscript, evidence comparison and blind review across study designs."""
import json
import re

from _codex_study import _object
import _event_paper as event_paper
from _event_paper import num, prose
import _scholar_model as model
import _study_stats as stats
from study_literature import uncovered

T = model.TEXT
COMPARISON = _object(overlap=T, difference=T, scope=model.choice("direct", "adjacent", "insufficient"))
ABSTRACT = _object(overlap=T, difference=T, scope=model.choice("methodological", "adjacent", "insufficient"))
FULL = _object(overlap=T, difference=T, target=T,
               scope=model.choice("same_target", "methodological", "adjacent", "insufficient"))
VERDICT = model.choice("accept", "minor_revision", "major_revision", "reject")


def experiments(design):
    if design in ("events", "history"):
        choices = stats.experiments("events")
        choices["influence"] = "Delete one observed ID at a time, holding the remaining keys and cohorts fixed."
        if design == "history":
            del choices["timeouts"]  # Already shown in the original draft.
            choices["history_screen"] = ("Compare the nested later samples with a paired bootstrap of screened "
                                         "minus unrestricted C and report C among the excluded active units.")
        return choices
    return stats.experiments(design)


def schema(stage, design, refs):
    if stage in ("author", "revise"):
        columns = dict(title=T, opening=T, takeaway=T, introduction=T, discussion=T, limitations=T, conclusion=T)
        if refs:
            columns["comparison"] = _object(**{
                r["id"]: FULL if r.get("full") else ABSTRACT if r.get("abstract_only") else COMPARISON for r in refs})
            if any(r.get("full") for r in refs):
                columns["contribution"] = T
        return _object(**columns)
    columns = dict(verdict=VERDICT, assessment=T, evidence=T, revisions=T)
    if stage == "review":
        columns.update(experiment=model.choice(*experiments(design)), concern=T, adverse=T)
    return _object(**columns)


def interval(bounds):
    if not bounds:
        return "withheld"
    return f"{num(bounds[0])} to {num(bounds[1])}"


def precision(boot, *, adaptive=False):
    bounds = boot["interval"]
    shown = interval(bounds)
    if adaptive and bounds:
        left, right = map(precise, bounds)
        if left == right and bounds[0] != bounds[1]:
            left, right = map(str, bounds)
        shown = f"{left} to {right}"
    return (f"The pointwise percentile range was {shown} "
            f"({boot['valid']:,} of {boot['draws']:,} draws defined).")


def rate(k, n, adaptive):
    if not n:
        return "NA"
    percent = 100*k/n
    shown = f"{percent:.4f}%"
    if adaptive and k and shown == "0.0000%":
        return f"{percent:.7f}%" if percent >= 1e-7 else f"{percent:.2e}%"
    return shown


def population(plan):
    if "population" in plan:
        return plan["population"]
    return {"events": "Recorded user IDs with an eligible key in each source and entry period.",
            "paired": "Observed units with both required measurements in the recorded setting.",
            "independent": "Observed units with an eligible value in one of the recorded groups."}[plan["design"]]


def scope_note(plan):
    note = ("### Target and limits of inference\n\n" + prose(population(plan)) + " "
            + (prose(plan["unit_note"]) + " " if plan.get("unit_note") else "")
            + "We describe the recorded units. Sampling intervals require comparable repeated sampling "
              "and independence across unit IDs. Shared environments or multiple IDs for one entity could "
              "violate that assumption. We cannot verify independence from distinct labels alone. "
              "Only the primary normal intervals are adjusted across sources. Bootstrap ranges are "
              "pointwise and do not adjust for the selection of analyses. ")
    if plan["design"] == "events":
        note += ("Redrawing one key per fixed user measures sensitivity to record selection. "
                 "Neither these draws nor inactivity rules provide a sampling interval.")
    else:
        note += "Changing the weight on repeated observations measures specification sensitivity."
    return note


def history_method(plan):
    h = plan["history"]
    start, split, end = h["boundaries"]
    context = (" We compare " + prose(h["context"]) + " immediately across that gap when both values are recorded."
               if h.get("context") else "")
    return f"""### Post hoc checks on record linkage and prior history

We treat these comparisons on the same archives as post hoc sensitivity analyses. We vary the
inactivity limit while keeping the originally selected keys. For threshold crossings between
horizons we inspect the first largest gap up to and including the crossing. We count IDs with
another key strictly inside that gap.{context} Neither diagnostic proves continuity.

We restart observation at {start} with equal entry periods split at {split} and ending just
before {end}. In this restart we use each ID's first valid event and its key, breaking ties by
file order. Follow-up counts only that key from this new entry. We then exclude IDs with any
valid event on any key in the {h['lookback_days']} days immediately preceding entry, including
the lower boundary. No ID can enter twice. A later entrant must already have been unobserved
since the restart, so the two groups can differ in how often this screen removes IDs.
The screen uses the same history length for both cohorts. It changes
eligibility, not the index event. No recorded activity does not prove a first-ever visit.
The nested comparison measures sensitivity to observed history. It cannot recover events
before the archive or isolate the original boundary bias. The restart also changes the
calendar, cohort width and key rule. Comparisons with the original estimate mix these changes."""


def precise(value):
    if value is not None and 0 < abs(value) < 0.00005:
        return f"{value:+.3g}"
    return num(value)


def event_language(text):
    """Map the fixed event-table vocabulary to exposure/outcome terminology."""
    terms = {"nonbuyers": "noncases", "nonbuyer": "noncase", "buyers": "cases", "buyer": "case",
             "purchase": "outcome", "purchases": "outcomes", "views": "exposures", "stores": "sources"}
    return re.sub(r"\b(?:" + "|".join(terms) + r")\b", lambda m: terms[m[0]], text.replace("A purchase", "An outcome"))


def custom_events(plan):
    data = plan["data"]
    return plan["design"] == "events" and (data["view"], data["purchase"]) != ("view", "purchase")


def history_detail(x):
    h = x["history"]
    (aa, ab), (ba, bb) = h["migration"]
    lines = ["### Record linkage and history checks for " + prose(x["label"]),
             f"From earliest eligible key to digest-selected key, {aa:,} IDs stayed in A, {bb:,} stayed in B, "
             f"{ab:,} moved from A to B and {ba:,} moved from B to A. "
             f"The share changing cohorts was {rate(ab+ba, x['units'], True)}.",
             "Across the largest gap, the context column shows matches over comparable pairs. "
             "Intervening counts IDs observed on a different key strictly between the two events."]
    if h["linkage"]:
        lines.append("| Change | IDs | Context | Intervening |\n|:---|---:|---:|---:|")
        for g in h["linkage"]:
            context = f"{g['same']}/{g['known']}" if g["known"] else "NA"
            lines[-1] += f"\n| {g['before']} to {g['after']} | {g['n']} | {context} | {g['intervening']} |"
    else:
        lines.append("There were no eligible threshold crossings.")
    lines += ["Post hoc inactivity sweep. Affected counts IDs whose state at either horizon differs from "
              "the uncut record. Changes count all transitions between horizons under the given rule. "
              "Paired counts give A then B. The two fractions show transitions from state 1 to 4 over "
              "the initial state 1 count in each cohort under that rule. C is in percentage points.",
              "| Gap | Affected | Changes | 0 to 4 | A 1 to 4 | B 1 to 4 | C |\n|---:|---:|---:|---:|---:|---:|---:|"]

    def pair(row, key):
        return " / ".join(map(str, row[key]))

    def ratio(row, i):
        return f"{row['buyers'][i]}/{row['at_risk'][i]}" if row["at_risk"][i] else "NA"

    for d in h["periods"]:
        minutes = d["minutes"]
        gap = f"{minutes//1440} d" if minutes % 1440 == 0 else f"{minutes} min"
        lines[-1] += (f"\n| {gap} | {d['affected']} | {pair(d,'changes')} | {pair(d,'new')} | "
                      f"{ratio(d,0)} | {ratio(d,1)} | {precise(d['estimate'])} |")
    lines += ["Later entry periods. The last count shows transitions from state 1 to 4 over all IDs "
              "initially in state 1. C compares the two later groups within a rule and is shown once per rule.",
              "| Rule | Group | IDs | Changes | 1 to 4 | C (points) |\n|:---|:---|---:|---:|---:|---:|"]
    for key, name in (("restarted", "All"), ("screened", "Screened")):
        d = h[key]
        for i, label in enumerate(("A", "B")):
            lines[-1] += (f"\n| {name} | {label} | {d['groups'][i]} | {d['changes'][i]} | "
                          f"{ratio(d,i)} | {precise(d['estimate']) if not i else ''} |")
    return "\n\n".join(lines)


def event_details(plan, x, adaptive):
    minutes = plan["gaps_minutes"][0]
    effect = x["episode"]
    high, low = x["contributions"]
    paragraphs = [event_paper.results({"label": x["label"]}, x, plan["data"]),
                  f"Changes in the high-group rate terms contributed {num(high)} points to C. "
                  f"The signed contribution of the low-group terms was {num(low)} points. "
                  + precision(x["bootstrap"]),
                  "The transition rates below use the earlier state as the denominator within each cohort.",
                  "| Change | A at risk | A rate | B at risk | B rate |\n|:---|---:|---:|---:|---:|"]
    for row in x["transitions"]:
        rates = [rate(k, n, adaptive) for k, n in zip(row["n"], row["risk"], strict=True)]
        paragraphs[-1] += (f"\n| {event_paper.transition(row)} | {row['risk'][0]} | {rates[0]} "
                           f"| {row['risk'][1]} | {rates[1]} |")
    paragraphs += [f"There were {x['multiple']:,} users with multiple eligible keys. The first outcome coincided "
                   f"with the threshold event in {x['tied']:,} selected keys by the longer horizon. "
                   f"Stopping at the first inactivity gap of at least {minutes} minutes altered the paired "
                   f"states of {effect['affected']:,} selected users. This left {effect['changed']:,} changes "
                   f"between horizons and C of {num(effect['estimate'])} points."]
    if effect["changed"] == 0:
        paragraphs.append("With no state changes under this rule, equality across the horizons follows "
                          "directly from the counts. It does not estimate the probability of returning "
                          "or demonstrate equivalence in future cohorts.")
    for g in x["gaps"]:
        if (g["before"], g["after"]) in ((1, 4), (0, 4)):
            paragraphs.append(f"For the {g['n']:,} {'transition' if g['n']==1 else 'transitions'} "
                              f"from {g['before']} to {g['after']}, "
                              f"the median time to threshold from entry was {g['median_elapsed']/86400:.2f} days. "
                              f"The median of the longest gap before or at crossing was {g['median_seconds']/3600:.2f} "
                              f"hours. Even the smallest of those maximum gaps was {g['min_seconds']/86400:.2f} "
                              f"days. A gap of at least {minutes} minutes preceded or ended at the crossing "
                              f"in {g['interrupted'][0]:,} {'case' if g['interrupted'][0]==1 else 'cases'}. "
                              f"The number of ties between purchase and crossing was {g['ties']:,}.")
    paragraphs += [f"From the latest included entry to the last recorded event, {x['coverage']:.3f} days were "
                   "observable. File-wide UTC ranges are shown below. The largest gap covers any two "
                   "successive events across all users, including the preceding file boundary.",
                   "| First event | Last event | Largest gap (s) |\n|:---|:---|---:|"]
    for f in x["files"]:
        paragraphs[-1] += f"\n| {f['first']} | {f['last']} | {f['longest']} |"
    result = "\n\n".join(paragraphs)
    if custom_events(plan):
        header, body = result.split("\n", 1)
        return header + "\n" + event_language(body)
    return result


def unit_details(x):
    return (f"### {prose(x['label'])}\n\n"
            f"We read {x['rows']:,} rows, with {x['missing']:,} missing identifiers or values, and excluded "
            f"{x['excluded']:,} identified units without the required measurements. Of the retained unit by group "
            f"cells, {x['repeated']:,} had repeated measurements. There were {x['units']:,} independent units.\n\n"
            f"| Group | Units | Mean |\n|:---|---:|---:|\n"
            f"| A | {x['groups'][0]} | {x['means'][0]:.6g} |\n| B | {x['groups'][1]} | {x['means'][1]:.6g} |\n\n"
            f"**B minus A = {num(x['estimate'])}.** The adjusted normal interval was {interval(x['interval'])}. "
            + precision(x["bootstrap"]) + f" Weighting all observations equally gave {num(x['weighted'])}.")


def extra_details(plan, label, choice, x):
    title = f"### {prose(label)}\n\n"
    if choice == "influence" and plan["design"] == "events":
        return (title + f"Deleting one ID at a time gave C from {precise(x['low'])} to {precise(x['high'])} "
                f"points. Of {x['units']:,} deletions, {x['undefined']:,} left an empty comparison group. "
                "We kept all other keys and cohort assignments fixed. Deletions within a given cohort and "
                "paired state have identical effects, so we computed each occupied cell once. "
                "This range diagnoses individual influence and has no probability coverage.")
    if choice == "history_screen":
        a = x["active"]
        return (title + f"The prior-active stratum had {a['groups'][0]:,} and {a['groups'][1]:,} IDs "
                f"in A and B with {a['changes'][0]} and {a['changes'][1]} state changes. Its C was "
                f"{precise(a['estimate'])} points. Screened minus unrestricted C in the restart was "
                f"{precise(x['delta'])} points. We resampled IDs within later cohorts and applied the "
                "screen to each draw of the unrestricted sample. "
                + (precision(x["bootstrap"]) if x["bootstrap"] else "The paired range was unavailable."))
    if choice == "timeouts":
        table = ["| Inactivity (min) | Altered users | Changes | C (points) |", "|---:|---:|---:|---:|"]
        for minutes, e in zip(plan["gaps_minutes"][1:], x["episodes"], strict=True):
            table.append(f"| {minutes} | {e['affected']} | {e['changed']} | {num(e['estimate'])} |")
        return title + "\n".join(table)
    if choice == "cohorts":
        a, b = x["held"]
        return (title + f"Holding every state change in A fixed gave C of {num(a)} points. "
                f"Holding every change in B fixed gave {num(b)} points.")
    if choice == "paired_timeout":
        rule = f"At {plan['gaps_minutes'][0]} minutes, restricted" if "history" in plan else "Restricted"
        return (title + f"{rule} minus original C was {num(x['delta'])} points. We resampled "
                "the same users for both definitions within each draw. " + precision(x["bootstrap"]))
    if choice == "influence":
        return title + f"Deleting one independent unit at a time gave estimates from {num(x['low'])} to {num(x['high'])}."
    note = ""
    if choice == "trim":
        note = " Counts removed at each tail by stratum were " + ", ".join(map(str, x["trim"])) + "."
    return title + f"The alternative estimate was {num(x['effect'])}." + note


def episode_table(plan, src, result):
    """Show the initial risk groups within each cohort under each inactivity rule."""
    lines = ["Counts after each inactivity rule follow. Changes count any state change. "
             "The last two columns give transitions into state 4 over the initial number at risk.",
             "", "| Minutes | Cohort | Changes | 0 to 4 | 1 to 4 |", "|---:|:---|---:|---:|---:|"]
    for index, (minutes, cells) in enumerate(zip(plan["gaps_minutes"], src["episodes"], strict=True)):
        total = 0
        for cohort, name in enumerate(("A", "B")):
            selected = [(a, b, n) for m, _, _, a, b, n in cells if m == cohort]
            changes = sum(n for a, b, n in selected if a != b)
            total += changes
            ratios = []
            for start in (0, 1):
                risk = sum(n for a, _, n in selected if a == start)
                moved = sum(n for a, b, n in selected if a == start and b == 4)
                ratios.append(f"{moved}/{risk}" if risk else "NA")
            lines.append(f"| {minutes} | {name} | {changes} | {ratios[0]} | {ratios[1]} |")
        if index and total != result["episodes"][index-1]["changed"]:
            raise ValueError("Cohort totals disagree with the inactivity experiment")
    return "\n".join(lines)


def methods(plan):
    data = plan["data"]
    if plan["design"] == "events":
        roles = dict(data, view="exposure", purchase="outcome") if custom_events(plan) else data
        method = event_paper.methods(roles, len(data["sources"])) + f"""

We select from keys with a first record in either entry cohort, then assign the user to that
key's cohort. The archive is left truncated. There is no history before its first record.
We require every calendar day in the observation span to be represented and check that the
latest eligible entry can reach the longer horizon. File coverage cannot guarantee continuous
observation of individuals. Using all keys gives users with more keys greater weight.

For a common alternative definition of a visit, we stop observing each selected key just
before the first event following at least {plan['gaps_minutes'][0]} minutes of inactivity.
No later episode is added as a new unit. The same truncation applies to views and purchases.
A change from state 1 to 4 necessarily crosses the threshold at or after the short horizon and after
purchase. A change from 0 to 4 can include a purchase at the same second as the crossing."""
        if custom_events(plan):
            mapping = (f"The exposure event is {prose(data['view'])}. The outcome event is {prose(data['purchase'])}. "
                       "A case is a unit with an observed outcome by the stated horizon. User and session "
                       "columns identify units and record groups, respectively.")
            method = event_language(method).replace("## Study design\n", "## Study design\n\n" + mapping + "\n", 1)
    else:
        paired = plan["design"] == "paired"
        definition = ("Only complete pairs contribute. We calculate each within-unit difference and average "
                      "these differences. We check that the result matches the difference of the two means."
                      if paired else "We reject identifiers shared by the two independent groups and take the "
                      "difference between their unit-level means.")
        method = f"""## Study design

The observational unit is identified by {prose(data['unit'])}. A denotes {prose(data['groups'][0])}
and B denotes {prose(data['groups'][1])}. We estimate B minus A in {prose(data['measure'])}.
We drop rows missing an identifier or outcome and reject nonfinite values and unknown labels.
Repeated measurements of {prose(data['value'])} within a unit and group are averaged first.
{definition} A second estimate weights all retained rows equally within each group.
This can give units with more observations greater influence.

Normal intervals use the sample variance of differences for paired observations or the sum of
the two independent mean variances for separate groups. We use a Bonferroni adjustment across
sources at a family level of 95%. We withhold a normal interval with fewer than 30 independent units
per stratum or zero estimated variance."""
    strata = {"events": "entry cohort, preserving joint classifications across both horizons",
              "paired": "the single set of complete pairs, keeping both observations together",
              "independent": "group, using unit averages"}[plan["design"]]
    return method + f"""

We resample whole units with replacement within {strata}. Each stratum keeps its original size.
We report pointwise 2.5th and 97.5th percentiles across {stats.DRAWS:,} draws with seed {stats.SEED}.
We withhold the range when fewer than 95% are defined or all are identical. With sparse changes
we treat these percentiles as descriptive sensitivity checks. They do not correct unobserved
selection, clustering across units or measurement error. Numerical differences are rounded for
display. Calculations use unrounded values."""


def overview(plan, rows):
    name = "C" if plan["design"] == "events" else "B minus A"
    unit = "percentage points" if plan["design"] == "events" else prose(plan["data"]["measure"])
    lines = []
    if plan["design"] == "events":
        a, b = plan["data"]["days"]
        lines.append(f"We measured how extending follow-up from {a} to {b} days changed the sensitivity of "
                     "a between-cohort purchase-gap comparison to excluding views at and after purchase (C).")
        if custom_events(plan):
            lines[0] = event_language(lines[0])
    for x in rows:
        s = f"In {prose(x['label'])}, {name} was {num(x['estimate'])} {unit} among {x['units']:,} units."
        if x["interval"]:
            s += f" The adjusted normal interval was {interval(x['interval'])}."
        if plan["design"] == "events":
            s += (f" Stopping at a {plan['gaps_minutes'][0]}-minute inactivity gap yielded "
                  f"{num(x['episode']['estimate'])} points.")
        lines.append(s)
    lines.append("Normal intervals assume independent units and an adequate normal approximation.")
    return " ".join(lines)

def safe_narrative(text, refs, plan):
    if set(text.get("comparison", {})) != {r["id"] for r in refs}:
        raise ValueError("Missing source comparison")
    # Acronyms containing digits are allowed only when present in public metadata.
    titles = " ".join([r["title"] for r in refs] + plan["data"]["references"])
    def inspect(value):
        if isinstance(value, dict):
            for child in value.values():
                inspect(child)
        elif (re.search(r"https?://|\[\s*[sS]?\d", value)
              or any(word not in titles or not re.search("[a-zA-Z]", word)
                     for word in re.findall(r"\w*\d\w*", value))):
            raise ValueError("Unverified numeric or citation claims in model prose")
    inspect(text)


def validation_summary(validation):
    lines = []
    for row in validation["results"]:
        name = prose(row["label"])
        if "original" not in row:
            lines.append(f"In the disjoint {name} sample the difference was {precise(row['estimate'])}.")
            continue
        tag = "secondary" if row["secondary"] else "same-horizon"
        a, b = row["days"]
        lines.append(f"The {tag} {name} follow-up with previously unseen IDs at {a} and {b} days "
                     f"gave C of {precise(row['original']['estimate'])} points.")
    return " ".join(lines)


def validation_sections(validation, *, adaptive=True):
    spec = validation["spec"]
    lines = ["## Prespecified follow-up", prose(spec["prediction"]),
             f"The local protocol was frozen on {validation['registered'][:10]} UTC before the follow-up "
             "calculation. This is a local record, not a public preregistration. We checked raw file digests "
             f"and screened against {validation['original_units']:,} distinct nonempty IDs from all original "
             "files, including observations outside the original entry periods. Exact ID matching cannot "
             "detect one entity using multiple IDs. Unrelated entities sharing an ID may be excluded."]
    if "gap_minutes" in spec["replication"]:
        lines.append(f"We required later calendar dates with coverage through the long horizon. After "
                     "excluding IDs used earlier we repeated the minimum-digest selection with the original "
                     "exposure threshold. We report the unrestricted comparison and the same selected "
                     f"keys stopped at the first gap of at least {spec['replication']['gap_minutes']:,} minutes. "
                     "A secondary schedule with different horizons cannot test the original numerical contrast. "
                     "The percentages below are transitions from state 1 to 4 among those initially in state 1. "
                     "Bootstrap ranges refer to unrestricted C and do not test equivalence.")
    return lines + validation_rows(validation["results"], adaptive)


def validation_rows(results, adaptive, *, archive=False):
    lines = []
    for row in results:
        if "original" not in row:
            lines.append(unit_details(row))
            continue
        title = "Secondary schedule" if row["secondary"] else "Original horizons"
        a, b, c = row["boundaries"]
        exclusion = ("observed before the new entry period" if archive
                     else "already seen in prior files or earlier validation samples")
        lines += [f"### {prose(row['label'])} · {title}",
                  f"Entry began on {a}, split on {b} and ended before {c}. The last record was "
                  f"{row['last']} UTC. Horizons were {row['days'][0]} and {row['days'][1]} days. "
                  f"Among {row['rows']:,} events, {row['missing']:,} lacked an identifier. We excluded "
                  f"{row['excluded']:,} entry IDs {exclusion}. "
                  f"The retained sample contained {row['retained']:,} IDs with no recorded overlap. "
                  f"A had {row['original']['groups'][0]:,} units and B had {row['original']['groups'][1]:,}.",
                  "| Rule | Changes A / B | A 1 to 4 | B 1 to 4 | C (points) |\n|:---|---:|---:|---:|---:|"]
        for tag, display in (("original", "Full linkage"), ("restricted", "Gap limit")):
            r = row[tag]
            joined = " / ".join(map(str,r["changes"]))
            ratios = [f"{n}/{d} ({rate(n,d,True)})" if d else "NA"
                      for n,d in zip(r["buyers"], r["at_risk"], strict=True)]
            lines[-1] += f"\n| {display} | {joined} | {ratios[0]} | {ratios[1]} | {precise(r['estimate'])} |"
        lines.append(precision(row["bootstrap"], adaptive=adaptive) if row["bootstrap"]
                     else "The range was unavailable.")
    return lines


def prediction_text(extension, stage, label):
    statuses = {True: "met", False: "failed", None: "not assessable"}
    checks = [f"{check['en']} ({statuses[check['met']]})" for check in extension["checks"]
              if check["stage"] == stage and check["label"] == label]
    return " and ".join(checks)


def revision_abstract(obs, rows):
    plan, validation = obs["plan"], obs["validation"]
    data = plan["data"]
    extension = validation["extension"]
    a, b = data["days"]
    exposure, outcome = map(prose, (data["view"], data["purchase"]))
    text = [f"This retrospective measurement study compared record linkage rules. C measures how "
            f"extending observation from {a} to {b} days changes the sensitivity of the between-cohort "
            f"outcome-rate gap contrast to counting {exposure} events at and after the first {outcome}. "
            f"Inactivity limits truncate both {exposure} and {outcome} records."]
    for x in rows:
        item = f"Original {prose(x['label'])} C was {precise(x['estimate'])} percentage points."
        lead = x.get("leading")
        if lead and (lead["before"], lead["after"]) == (1,4):
            item += (f" {sum(lead['n']):,} initially low-exposure cases reached the threshold after the "
                     f"outcome from day {a} inclusive to day {b} exclusive. Holding their classifications "
                     f"fixed gave {precise(lead['held'])} points.")
        text.append(item)
    if "history" in plan:
        text.append("Prior-activity screens on overlapping records were exploratory.")
    sections = [" ".join(text)]
    for row in validation["results"] + [extension["row"]]:
        name = prose(row["label"])
        stage = extension["mode"] if row is extension["row"] else "prior"
        if stage == "archive":
            tag = "Later entrants with distinct IDs in overlapping files"
        elif row["secondary"]:
            tag = "Secondary short-window comparison" if row["days"][1] < b else "Secondary comparison"
        else:
            tag = "Disjoint follow-up"
        s = (f"{tag} in {name} at {row['days'][0]} and {row['days'][1]} days gave "
             f"C of {precise(row['original']['estimate'])} points.")
        checks = prediction_text(extension, stage, row["label"])
        if checks:
            s += f" We evaluated {checks}."
        if stage != "prior":
            k, n = row["original"]["buyers"], row["original"]["at_risk"]
            s += (f" Observed transitions were {k[0]:,}/{n[0]:,} and {k[1]:,}/{n[1]:,}. "
                  f"The gap limit gave C of {precise(row['restricted']['estimate'])} points.")
        sections.append(s)
    return "\n\n".join(sections)


def extension_sections(validation):
    extra = validation["extension"]
    archive = extra["mode"] == "archive"
    row = extra["row"]
    minutes = validation["spec"]["replication"]["gap_minutes"]
    lines = ["## Additional test at the original horizons", prose(extra["availability"]),
             f"We fixed the new entry windows and check definitions locally on {extra['registered'][:10]} "
             "UTC before computing this comparison. We used the original exposure threshold, key "
             f"selection rule and horizons. The first gap of at least {minutes:,} minutes ends observation "
             "of both exposure and outcome. A directional check compares point estimates only. "
             "The earlier exploratory sweep cannot establish an optimal gap."]
    if archive:
        lines.append(f"This is an internal temporal check. We screened against {extra['screened']:,} "
                     "nonempty IDs recorded before entry across the original sources, including rows "
                     "without a usable key. Entry followed the earlier entry windows, but the observation "
                     "calendar and source files overlap. The separate later-file samples had already excluded "
                     "every ID in the original files, including these entrants. The additional comparison "
                     "uses distinct recorded units. It cannot demonstrate replication in an entirely new period.")
    else:
        lines.append(f"The new files start after all previous observations. We screened against "
                     f"{extra['screened']:,} distinct IDs across the earlier files.")
    lines.extend(validation_rows([row], True, archive=archive))
    lines.append("The previously recorded checks and the new checks are evaluated separately. Earlier "
                 "criteria were encoded for this comparison after the earlier estimates were known. "
                 "The new entry windows were selected within the limits of data availability.")
    table = ["| Sample | Source | Criterion | Outcome |", "|:---|:---|:---|:---|"]
    for check in extra["checks"]:
        state = {True:"Met", False:"Failed", None:"Undefined"}[check["met"]]
        tag = "Earlier" if check["stage"] == "prior" else "Additional"
        table.append(f"| {tag} | {prose(check['label'])} | {check['en']} | {state} |")
    lines.append("\n".join(table))
    if extra["paired"]:
        lines.append("For additional exploratory uncertainty checks, each within-cohort bootstrap draw "
                     "keeps both horizons and linkage rules together for each ID. Ranges are descriptive "
                     "and pointwise. Sparse crossings can make such ranges unstable.")
    for item in extra["paired"]:
        label = ("The A minus B difference in transition rates from state 1 to 4"
                 if item["rule"] == "earlier_higher" else "Limited minus unrestricted absolute C")
        lines.append(f"{label} was {precise(item['estimate'])} percentage points. "
                     + (precision(item["bootstrap"], adaptive=True) if item["bootstrap"] else "Range withheld."))
    return lines


def selection_table(groups):
    lines = ["The first three counts start from the original earliest key. A switch within a cohort "
             "leaves its label unchanged. The last three columns use the overlapping restart and show "
             "its entry count, prior-activity exclusions and excluded state 1 to 4 transitions.",
             "| Group | Same key | Switched | Moved | Restart | Removed | Lost 1 to 4 |",
             "|:---|---:|---:|---:|---:|---:|---:|"]
    for d in groups:
        lines.append(f"| {d['cohort']} | {d['same']} | {d['replaced']} | {d['moved']} | {d['entered']} | "
                     f"{d['excluded']} ({rate(d['excluded'],d['entered'],True)}) | {d['removed']} |")
    return [lines[0], "\n".join(lines[1:])]


def count_appendix(obs, rows):
    from collections import Counter
    import _event_analysis as event
    from _study_history import later_groups

    def margins(title, days, cases):
        block = [f"### {prose(title)}"]
        for pre, name in enumerate(("Full", "Pre")):
            lines = [f"| {name} | Day | A high | A low | B high | B low |",
                     "|:---|---:|---:|---:|---:|---:|"]
            for label, counts, estimate in cases:
                if event.optional(counts) != estimate:
                    raise ValueError("Published contrast and counts disagree")
                for j, day in enumerate(days):
                    groups = event.marginal(counts, bool(j))
                    cells = [f"{y}/{n}" for group in groups for y,n in event.cells(group,pre)]
                    lines.append(f"| {label} | {day} | " + " | ".join(cells) + " |")
            block.append("\n".join(lines))
        return block

    blocks = ["## Appendix. Outcome counts and denominators",
              "Each fraction gives outcomes over units. Full and Pre retain their original definitions. "
              "Time limits end the record at the first qualifying gap. Restart and Screen use the "
              "later overlapping sample. Uncut and Limited use the disjoint follow-up. A zero denominator "
              "means the corresponding rate is undefined."]
    for src, result in zip(obs["sources"],rows,strict=True):
        if "history" not in result:
            continue
        h = result["history"]
        cases = []
        for r, pairs in zip(h["periods"],src["episodes"],strict=True):
            counts = Counter()
            for m, _, _, a, b, n in pairs:
                counts[m,a,b] += n
            t = r["minutes"]
            cases.append((f"{t//1440} d" if t%1440 == 0 else f"{t} min", counts, r["estimate"]))
        active, clean = later_groups(src)
        cases.extend([("Restart",active + clean,h["restarted"]["estimate"]),
                      ("Screen",clean,h["screened"]["estimate"])])
        blocks.extend(margins(result["label"]+" · original records",obs["plan"]["data"]["days"],cases))
    extension = obs["validation"].get("extension")
    for result in obs["validation"]["results"] + ([extension["row"]] if extension else []):
        cases = [(title, event.table(result[tag]["counts"]),result[tag]["estimate"])
                 for title,tag in (("Uncut","original"),("Limited","restricted"))]
        note = " · additional entrants" if extension and result is extension["row"] else " · follow-up"
        blocks.extend(margins(result["label"]+note, result["days"],cases))
    return blocks


def article(obs, rows, refs, text=None, follow=None, retrieved=0):
    plan = obs["plan"]
    linked = "linkage" in obs
    validation = obs.get("validation")
    extension = (validation or {}).get("extension")
    # Replay the original signed first draft verbatim. Revisions and new studies use adaptive precision.
    archived = bool(validation and not validation.get("report_format") and not follow)
    full = [r for r in refs if r.get("full")]
    current = bool(full) or not refs or refs[0].get("abstract_only")
    if text:
        safe_narrative(text, refs, plan)
    title = prose(text["title"]) if text else "Unit-level analysis"
    summary = overview(plan, rows)
    restarts = []
    if (follow or validation) and "history" in plan:
        for x in rows:
            lead = x["leading"]
            h = x["history"]
            label = prose(x["label"])
            if lead and lead["held"] is not None:
                n = sum(lead["n"])
                before, after = lead["before"], lead["after"]
                detail = (f"holding {n:,} {'key' if n == 1 else 'keys'} at the earlier classification "
                          f"for the most influential transition gave C of {precise(lead['held'])}.")
                if before in (0, 1) and after == 4:
                    group = "initially low-view " + ("buyers" if before else "nonbuyers")
                    if n == 1:
                        group = group.removesuffix("s")
                    if validation and before == 1:
                        short, long = plan["data"]["days"]
                        detail = (f"{n:,} {group} reached the threshold after purchase, from day {short} "
                                  f"inclusive to day {long} exclusive. Holding their earlier classification "
                                  f"gave C of {precise(lead['held'])}.")
                    else:
                        detail = (f"keeping the {n:,} {group} who reached the threshold at or after "
                                  f"purchase in the earlier category gave C of {precise(lead['held'])}.")
                summary += f" In {label}, " + (event_language(detail.replace("low-view", "low-exposure"))
                                              if custom_events(plan) else detail)
            restart = (f" In the later {label} sample, C was {precise(h['restarted']['estimate'])} before "
                       f"and {precise(h['screened']['estimate'])} after the prior-activity screen.")
            if validation and not archived:
                restarts.append(f"For {label}, C changed from {precise(h['restarted']['estimate'])} "
                                f"to {precise(h['screened']['estimate'])} points.")
            else:
                summary += restart
    if validation:
        if restarts:
            summary += ("\n\nIn an exploratory restart using overlapping records, we excluded IDs with "
                        "observed prior activity. " + " ".join(restarts))
        elif "history" in plan:
            summary += " These later restart screens are post hoc sensitivity checks on overlapping records."
        summary += (" " if archived else "\n\n") + validation_summary(validation)
    if linked:
        import study_linkage as linkage
        summary = linkage.abstract(obs)
        if not text:
            title = "Retrospective comparison of record linkage rules"
    elif extension:
        summary = revision_abstract(obs, rows)
        if "retrospective" not in title.lower() or "linkage" not in title.lower():
            title += " — A Retrospective Comparison of Record Linkage Rules"
    if text:
        summary = prose(text["opening"]) + " " + summary + " " + prose(text["takeaway"])
    out = ["---\npapersize: a4\ngeometry: margin=24mm\n---", "# " + title, "## Abstract", summary,
           "## Research question", prose(obs["question"])]
    if text:
        out.append(prose(text["introduction"]))
    out += ["## Comparison with prior work",
            f"Searches of OpenAlex and Crossref retained {retrieved} distinct records. We selected "
            f"{len(refs)} by title and abstract term coverage, favoring complementary concepts. "
            "We compare only what these abstracts report. The search does not establish priority "
            "or exclude closer studies. We did not verify full texts." if retrieved else
            "No literature search has been recorded. Originality remains undetermined."]
    if full:
        nf, na = len(full), len(refs) - len(full)
        counts = (f"{nf} locally accessible full texts and {na} abstracts without a verified body" if archived
                  else f"{nf} full {'text' if nf == 1 else 'texts'} and {na} abstract-only "
                  f"{'record' if na == 1 else 'records'}")
        out[-1] = (f"From {retrieved} distinct records retrieved via OpenAlex and Crossref, we compared "
                   f"{counts}. We scanned all extracted pages and compared the unit, time window, "
                   "endpoint and estimand using located passages. Text availability and manual passage "
                   "selection limit coverage. A missing term cannot establish novelty or priority.")
    if retrieved:
        out.append("Search terms included " + ", ".join(prose(q) for q in plan["queries"]) + ".")
        if current and not full:
            out.append("Abstracts can motivate a method or describe a related question. They do not "
                       "independently verify the present result or establish that both studies "
                       "estimate the same quantity.")
            for group in uncovered(plan, refs):
                out.append("No shortlisted title or abstract matched the declared topic terms "
                           + ", ".join(map(prose, group)) + ".")
    for i, r in enumerate(refs, 1):
        if full:
            info = r.get("full")
            location = "Abstract only"
            if info:
                page_list = ", ".join(map(str,sorted({p["page"] for p in info["passages"]})))
                location = f"Full text, PDF pages {page_list}"
            if text:
                item = text["comparison"][r["id"]]
                scope = item["scope"].replace("_", " ").capitalize()
                out.append(f"**[{i}] {scope}.** {location}. " + " ".join(
                    prose(item[k]) for k in ("target", "overlap", "difference") if k in item))
            else:
                out.append(f"[{i}] {prose(r['title'])}. {location}.")
            continue
        if text:
            item = text["comparison"][r["id"]]
            out.append(f"**[{i}] {item['scope'].capitalize()} evidence.** {prose(item['overlap'])} "
                       + prose(item["difference"]))
        else:
            out.append(f"[{i}] {prose(r['title'])}. Matched terms include " + ", ".join(map(prose, r["signals"])) + ".")
    if full and text:
        out.extend(["### Scope of the contribution", prose(text["contribution"])])
        if linked:
            matches = sum(item["scope"]=="same_target" for item in text["comparison"].values())
            out.append(f"Of the inspected works, {matches} were classified as estimating the same "
                       "quantity. This is a statement about the evidence examined here. It cannot "
                       "establish priority or exclude other studies with the same target.")
    out.append(methods(plan))
    if current:
        out.append(scope_note(plan))
    if "history" in plan:
        out.append(history_method(plan))
    if linked:
        out.extend(linkage.methods(obs))
        if "linkage_symbol" in obs:
            out.extend(["### What the three uncertainty summaries measure",
                        "D compares the two cohorts at one horizon. J compares linkage rules on the "
                        "same selected keys. The original normal intervals for C adjust across sources "
                        "using Bonferroni. The pointwise bootstrap ranges for C and J resample IDs within "
                        "cohort, keeping both horizons and both rules together. They do not adjust for "
                        "multiple comparisons. The key draw percentiles keep IDs fixed and reselect one "
                        "eligible key per ID. These describe selection sensitivity, not sampling uncertainty. "
                        "Restarting entry or excluding prior activity changes eligibility. Those comparisons "
                        "and the original gap sweep are exploratory. No optimal cutoff is inferred."])
        if "holdout" in obs:
            import study_holdout
            out.extend(study_holdout.sections(obs))
            if "opportunities" in obs:
                import study_opportunities
                out.extend(study_opportunities.earlier_context(obs))
        if "opportunities" in obs:
            out.extend(study_opportunities.tables(obs,rows))
        out.extend(linkage.results(obs, rows))
        main = out
        out = ["## Appendix. Original estimates and alternative observation rules"]
    else:
        out.append("## Results")
    for x in rows:
        out.append(event_details(plan, x, obs.get("rate_format") == "adaptive")
                   if plan["design"] == "events" else unit_details(x))
        if "history" in x:
            out.append(history_detail(x))
            if validation:
                out.extend(selection_table(validation["history_counts"][x["label"]]))
    if (follow or validation) and "history" in plan and "opportunities" not in obs:
        table = ["### Sampling and record selection", "Only the first column of ranges adjusts for the "
                 "number of sources. The last column gives the 2.5th and 97.5th percentiles holding "
                 "the IDs fixed and varying the selected keys. "
                 "The inactivity sweep above changes record definitions. All entries use percentage points.",
                 "| Source | Adjusted normal | Pointwise bootstrap | Key draw percentiles |",
                 "|:---|:---|:---|:---|"]
        for x in rows:
            q = x["redraw"]["quantiles"]
            table.append(f"| {prose(x['label'])} | {interval(x['interval'])} | "
                         f"{interval(x['bootstrap']['interval'])} | {interval(q[::2] if q else None)} |")
        out.extend([table[0], table[1], "\n".join(table[2:])])
    if validation:
        out.extend(validation_sections(validation, adaptive=not archived))
    if extension:
        out.extend(extension_sections(validation))
    if follow and "choice" in follow:
        out.extend(["## Additional sensitivity analysis", "We selected this check after inspecting the primary "
                    "results. It uses the same observed units. The recorded plan was to "
                    + experiments("history" if "history" in plan else plan["design"])[follow["choice"]].lower()])
        out.append(follow["tables"])
        if extension and follow["choice"] == "history_screen":
            out.append("The comparison of the excluded group with the retained group is a post hoc "
                       "diagnostic. Its direction was considered after the main estimates were known. "
                       "It was outside the initial study plan and the frozen temporal predictions.")
        if follow["choice"] == "paired_timeout" and "history" in plan:
            out.append("A reduction is the original C minus the restricted C, the opposite sign to the "
                       "restricted-minus-original differences reported here.")
    if linked:
        details, out = out, main
    if text:
        out.extend(["## Discussion", prose(text["discussion"]), "## Limitations", prose(text["limitations"]),
                    "## Conclusion", prose(text["conclusion"])])
        if linked and (extension or "holdout" in obs):
            out.append(linkage.conclusion(obs))
    out.extend(["## Reproducibility",
                "The project stores the analysis plan, input file digests, unit summaries, source records "
                "and calculations. Run `python scripts/study.py verify PROJECT --replay` from the matching "
                "Think Tank checkout to replay the saved measurements, including additional tests. "
                "Add `--plan PLAN` to verify the original data digests. "
                "For a fresh reduction run `python scripts/study.py prepare PROJECT --plan PLAN` "
                "in a new research project, followed by `python scripts/study.py run PROJECT`. "
                "These checks do not independently validate how the source observations were collected."
                + (" Codex assisted with interpretation and writing. All numerical tables were computed locally." if text else "")])
    if validation:
        out[-1] = ("Use the matching Think Tank checkout. Run \x60python scripts/study.py verify PROJECT "
                   "--plan PLAN\x60 to check the original and later input digests, recompute contrasts from "
                   "stored counts and check manuscript receipts. Use \x60python scripts/study.py check-texts "
                   "PROJECT --plan TEXTS\x60 for the source pages. The local registration links the prior "
                   "study, input definitions and dated prediction. For a new reduction, initialize an empty "
                   "project and run \x60python scripts/study.py register PROJECT --plan PLAN\x60 followed by "
                   "\x60python scripts/study.py validate PROJECT --plan PLAN\x60 with the same underlying files. "
                   "Independent reproduction requires access to those files and the original study. "
                   "These checks cannot establish how the identifiers were generated."
                   + (" Codex assisted with interpretation and writing. All tables were computed locally." if text else ""))
    if extension:
        out.append("The revision plan references the completed earlier follow-up. Keep both earlier "
                   "projects in place. PLAN denotes the additional entry plan, stored alongside the data. "
                   "TEXTS denotes the earlier full-text manifest. Run `python scripts/study.py counts "
                   "PROJECT --plan PLAN` once to export the joint state tables. The next verification "
                   "also checks that export. The registration time is a local timestamp.")
    if linked:
        start = out.index("## Reproducibility")
        out[start+1:] = [
            "Create a new research project with this question. From a matching Think Tank checkout run "
            "`python scripts/study.py linkage NEW --plan SOURCE/research.json`, where SOURCE is the "
            "earlier event study. Keep linked projects in place. The analysis uses paired state counts "
            "and a local digest of its inputs. Run `python scripts/study.py verify NEW` to regenerate "
            "the comparisons and check the saved text. To verify raw file digests, add the source "
            "study's original `--plan PLAN`. A new reduction requires access to those files.",
            f"We used {stats.DRAWS:,} within-cohort resamples with seed {stats.SEED} reset for each "
            "comparison. We drew whole joint states and evaluated both rules on every draw. Undefined "
            "draws are omitted. The range is withheld if fewer than 95% are defined or if all values "
            "coincide. The appendices give the main paired counts and earlier selection checks."
            + (" Codex assisted with writing. All measurements were computed locally." if text else "")]
        if "holdout" in obs:
            out[start+1] = ("From a matching Think Tank checkout, keep the reviewed linkage project "
                            "and its linked sources in place. In an empty project run "
                            "`python scripts/study.py register NEW --plan PLAN` followed by "
                            "`python scripts/study.py validate NEW --plan PLAN`. PLAN is the locally "
                            "frozen holdout specification alongside the normalized files. "
                            "Run `python scripts/study.py verify NEW --plan PLAN` on the completed "
                            "project to check all file digests, paired calculations and text receipts. "
                            "A fresh reduction requires the original files.")
            if "opportunities" in obs:
                out[start+1] += (" The plan also references the reviewed external project. Validation "
                                 "recounts prior gaps from event files and verifies the complete paired "
                                 "tables before testing the new source. Keep all archives beside PLAN.")
            if "pooled_gaps" in obs["holdout"]:
                out[start+1] += (" For the separate exploratory check run "
                                 "`python scripts/study.py pool-keys NEW --plan PLAN` after validation "
                                 "and before requesting a revision.")
        if full:
            out.append("Use `python scripts/study.py check-texts NEW --plan TEXTS` with the original "
                       "document manifest to check page locations against the local sources.")
    if refs:
        out.append("## References")
    for i, r in enumerate(refs, 1):
        authors = prose(", ".join(r["authors"])) if r["authors"] else "Authors unavailable"
        out.append(f"[{i}] {authors} ({r['year'] or 'undated'}). {prose(r['title'])}. "
                   f"{prose(r['venue'])} [Record]({r['url']})")
        if r.get("full"):
            info = r["full"]
            out[-1] += f" [Text consulted]({info['url']}) ({prose(info['version'])})."
    notes = list(plan["data"]["references"])
    if validation:
        notes.extend(validation["spec"]["references"])
    if extension:
        notes.extend(extension["references"])
    if "opportunities" in obs:
        notes.extend(obs["opportunities"]["earlier"]["reg"]["spec"]["references"])
    if "holdout" in obs:
        notes.extend(obs["holdout"]["reg"]["spec"]["references"])
    if notes:
        out.append("## Data and source notes")
        for note in notes:
            prefix, _, url = note.rpartition(" ")
            out.append(f"{prose(prefix)} [Source]({url})" if re.fullmatch(r"https://[\w./:#-]+", url) else prose(note))
    if linked:
        out.extend(details)
        out.extend(linkage.joint_appendix(obs))
    if validation and plan["design"] == "events":
        out.extend(count_appendix(obs, rows))
    if extension:
        from study_counts import transitions
        out.append(transitions(obs, rows, embedded=True).strip())
    return "\n\n".join(out) + "\n"


def prompt(stage, design, refs, manuscript, review=None, follow=None, *, review_options=None):
    context = {"manuscript": manuscript, "sources": [
        {k: r[k] for k in ("id", "title", "abstract", "excerpt")} for r in refs]}
    for packet, source in zip(context["sources"], refs, strict=True):
        if source.get("full"):
            record = source["full"]
            packet.update(version=record["version"], page_count=len(record["page_hashes"]),
                          passages=record["passages"], term_locations=record["signals"])
    if stage in ("author", "revise"):
        task = """Write the narrative of a careful empirical research paper for an English-language journal.
The supplied manuscript contains the question, numerical abstract, methods, results and sources.
The renderer keeps those measurements and supplies citation labels. Write an informative short title,
one concise opening sentence and one takeaway sentence for the abstract, introduction, discussion,
limitations and conclusion. About seven hundred words total. For each shortlisted source state the specific
overlap and the precise difference from this study, limited to what the supplied abstract supports. Distinguish
direct comparisons, adjacent work and insufficient evidence. Do not assert priority. Interpret effect size,
unit validity, observation limits, weighting, sparse changes and uncertainty as applicable. Give a falsifiable
follow-up. Use no digits in ANY prose, even dates, percentages and citation markers. Spell quantities in
words or leave them to the existing numeric results. Use no URLs, raw source IDs, headings or markup."""
        if stage == "revise" and follow.get("linkage"):
            if review:
                context["critique"] = review["revisions"]
            task += """ Write a new paper answering the NEW question in the supplied quantitative draft.
Center the signed within-key change under linkage rules. Use a concrete, concise retrospective
title and plain language. Explain C and distinguish stopping exposure from stopping outcome
ascertainment. The numerical abstract, component estimates, sparse-event checks, prediction
outcomes by sample and limits of the literature search are rendered automatically. Avoid repeating
their lists. Describe the substantive difference between sign, magnitude and uncertainty.
Interpret the actual sparse interval and single-event perturbations. A signed paired contrast is
different from an absolute-value change near zero. A negative percentile range on the latter does
not establish attenuation. Separate overlap and eligibility checks from within-key measurements,
and internal later entry from fully disjoint calendar evidence. Retain negative findings and scope
the conclusion to the inspected literature and samples. Refrain from causal claims. Do not mention
earlier reviews or judgments. Describe what future evidence could change the conclusion."""
            if follow.get("holdout"):
                task += """ D refers only to the cohort contrast. J is the signed linkage change.
Keep the new frozen test separate from the exploratory sweep. Explain the chance for a gap to arise
under the observed key system. Distinguish replication within the same source from transport across
sources. Different ID systems do not establish person-level independence. Treat a structural zero as
uninformative about longer-lived keys. Do not imply that a failed check proves the opposite.
The abstract and conclusion already include all prediction outcomes. Keep the narrative concise."""
                task += """ Interpret any pooled-key result only as exploratory and state how it differs
from the prespecified comparison. It cannot rescue a failed prediction."""
            if follow.get("opportunities"):
                task += """ The latest external test requires actual gaps on the same selected key.
Explain how gap opportunities differ from changed classifications. Interpret both joint component
ranges, high group sizes and post hoc single-ID sensitivity. Distinguish the new source from any earlier external comparison,
including overlapping calendars and previously inspected archives. Do not count exploratory pooling
as replication. Summarize what is left to test at the original source with frozen directional and
component criteria. Keep the opening and takeaway very short and avoid restating the numerical lists."""
        elif stage == "revise":
            context.update(critique=review, additional={"choice": follow["choice"], "tables": follow["tables"]})
            if "extension" in follow:
                context["critique"] = review["revisions"]
                context["additional"]["later_entry_analysis"] = follow["extension"]
                task += """ The provided paper predates the additional entry analysis. Use the new observations
and update the conclusion. State the specific retrospective measurement problem in a concise title,
including the terms retrospective and linkage. The renderer includes both stream cutoffs, all point
prediction outcomes, and complete transition matrices in the revised paper. Explain the discrepancy
between matching point directions and uncertain magnitudes. Separate a new sample inside earlier files
from completely later observations. Treat the excluded-stratum direction as post hoc relative to the
primary protocol. A sweep cannot identify an optimal threshold. Do not invent a prospective test or
describe changes in printed numeric precision. Refer to actual data availability."""
            task += """ Rewrite the narrative in light of the critique and the newly computed test.
Explicitly address what that test does to the interpretation, including any adverse result. Retain
unresolved objections. Do not reproduce the critique, past decisions or reviewer identity in the article."""
    else:
        task = """Independently referee the supplied manuscript for an empirical journal. Write concise
Korean comments in assessment, evidence and revisions. Give a decision, audit calculations against
the displayed counts, judge whether the observational unit supports the claim, separate sampling
from sensitivity, check novelty and support against the abstracts, and specify essential next steps.
Do not reward software automation. Assess only the supplied article on its merits."""
        if stage == "review":
            context["permitted_experiments"] = experiments(design) if review_options is None else review_options
            task += """ Select the most discriminating single permitted additional experiment. In Korean
explain which unresolved concern it addresses and specify a directional adverse result before seeing
it. This is a sensitivity test on the available data. Do not invent results or commands."""
    if any(r.get("full") for r in refs):
        task = task.replace("the supplied abstract supports", "the located evidence supports")
        task = task.replace("against the abstracts", "against the located evidence")
        task += """ Distinguish full-text passages with page locators from abstract-only records. Compare
the precise target, unit, timing and endpoint. Lexical hits alone cannot establish comparability.
Where requested, use target to state the cited study's estimand, and same_target only for an actually
matching definition. Distinguish adjacent outcomes from methodological evidence. State the narrow
contribution relative to the inspected set. Do not claim a first or infer absence from an unreported
term. Keep source identifiers and page numbers out of author prose. The renderer inserts them.
Separate the original evidence, overlapping exploratory analyses and any later disjoint data.
Evaluate the frozen prediction as stated. A changed horizon is a secondary comparison. A small
observed magnitude alone cannot establish equivalence, and a post hoc sweep cannot select an
optimal cutoff. A repeated ID does not prove continuous observation or identity."""
        if stage == "review":
            task += " Choose exactly one listed experiment. Your concern and adverse criterion must name that same test."
    elif refs and refs[0].get("abstract_only"):
        task = task.replace("direct comparisons, adjacent work", "methodological links, adjacent work")
        task += """ Work within the stated target and unit of observation. The literature consists of
abstracts only. Methodological resemblance can motivate a check but cannot confirm the same numerical
effect or estimand. Use methodological for shared measurement issues, adjacent for related outcomes
or domains and insufficient where the supplied evidence cannot support a comparison. Distinguish
corrected sampling intervals from pointwise resampling and changes to observation rules."""
        if design == "history":
            task += """ Address the post hoc multi-day sweep, intervening keys and context consistency,
the timing of state changes, cohort migration and the nested history comparison. Do not infer a
single visit, identify individuals, assert a provider timeout or claim to correct pre-archive bias.
Treat restarted cohorts as a sensitivity analysis on overlapping data, not an independent replication."""
    return "\n\n".join((model.RULES, task, "DATA", json.dumps(context, ensure_ascii=False, allow_nan=False)))


def report(answer):
    out = event_paper.critique({k: answer[k] for k in ("verdict", "assessment", "evidence", "revisions")})
    if "experiment" in answer:
        out += (f"\n## 선택한 추가 실험 · {answer['experiment']}\n\n{prose(answer['concern'])}"
                f"\n\n### 결과를 보기 전에 정한 반대 근거\n\n{prose(answer['adverse'])}\n")
    return out
