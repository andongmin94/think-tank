"""Render the numeric record locally. The model supplies interpretation, never table cells."""
import json
import re

import _scholar_model as model
from _codex_study import _object
from _event_analysis import SEED

TEXT = model.TEXT
AUTHOR = _object(title=TEXT, motivation=TEXT, takeaway=TEXT, introduction=TEXT, related_work=TEXT,
                 interpretation=TEXT, limitations=TEXT, conclusion=TEXT)
REVIEW = _object(verdict=model.choice("accept", "minor_revision", "major_revision", "reject"),
                 assessment=TEXT, evidence=TEXT, revisions=TEXT)
DESCRIPTIONS = ["nonbuyer below threshold", "buyer below threshold", "nonbuyer above or at threshold",
                "buyer reaching the threshold before purchase",
                "buyer reaching the threshold at or after purchase"]
INSTRUCTIONS = """Write the narrative of an exploratory empirical article in English. Use the computed report
below. The renderer inserts the research question, study design, numeric abstract sentence, methods, full
results, caveats and references for you. Give a short, informative title, one sentence each for motivation
and takeaway in the abstract, a substantive introduction, a critical related_work section tied to the
supplied reference notes, a discussion in interpretation, limitations and a concise conclusion. Explain
what changes and why, how sparse opportunities constrain transfer, competing explanations, the most
influential state transition and a falsifiable next study. Do not treat a diagnostic freeze as a causal
intervention. Keep selection variation separate from sampling uncertainty. No predictions, universal
claims or invented source details. Use about seven hundred words in total. In ALL fields use words for
numbers, no digits at all except individual reference markers like [1] in related_work. No numeric
measurements, URLs, Markdown, headings or commands. Separate paragraphs with blank lines."""
REFEREE = """Act as a skeptical empirical journal referee, independent of the authors. Read the new article
below. Check the data definitions, calculations, denominator sensitivity, state interpretation, sparse
transfer evidence, reference support, novelty and inference. Distinguish evidence already present from
what would require fresh data or tests. Give a journal recommendation and short, specific comments in
Korean. Cite concrete values and sections in evidence. Prioritize essential revisions, with a practical
criterion for each. Do not infer unsupported effects or reward completion of a software workflow."""


def prose(text):
    # Treat user and model text as prose, never executable Pandoc/TeX or images.
    return "\n\n".join(re.sub(r"([\\`*$#_<>!~{}|^])", r"\\\1", " ".join(p.split()))
                       for p in text.strip().split("\n\n") if p.strip())


def num(value):
    if value is None:
        return "NA"
    return "0.0000" if abs(value) < 0.00005 else f"{value:+.4f}"


def transition(row):
    return f"{row['before']} to {row['after']}"


def headline(label, result):
    lead = result["leading"]
    n = sum(result["changed"])
    text = (f"In {label}, C was {num(result['c'])} percentage points "
            f"({n:,} changed states among {result['users']:,} users).")
    if lead:
        size = sum(lead["n"])
        text += (f" The most influential change involved {size:,} "
                 f"{'user' if size == 1 else 'users'}. Holding just this group at its "
                 f"earlier classification gave {num(lead['held'])} points.")
    return text


def methods(plan, count):
    start, split, end = plan["boundaries"]
    short, long = plan["days"]
    return f"""## Study design

Entry cohort A starts on {start} and cohort B on {split}. Each ends at the next boundary, with {end} as
the exclusive end for B. All times are UTC. A key pairs a recorded user with a session code. Entry
is the first observed event for that key in the available files. A key may span long gaps. It need
not represent a continuous visit. We keep one key per user in each source, choosing the smallest
SHA-256 digest of user, a vertical bar and session code in that order. We do not link stores.

From entry until just before day {short} or day {long}, a buyer has at least one {plan['purchase']}
event. Full counts every {plan['view']} event, including repeats. Pre counts only those strictly
before the first purchase, so ties do not count. For nonbuyers the two counts coincide.
High means at least {plan['thresholds'][0]} views. A purchase affects both the outcome and when Pre stops.
This is a retrospective measurement comparison, unsuitable for prospective prediction.

### Estimand and checks

At each horizon, take the purchase percentage among high keys minus that among low keys.
Subtract the gap in A from the gap in B to obtain D, separately for Full and Pre.
R is D under Pre minus D under Full. Our contrast C is R at {long} days minus R at {short} days.
All differences are in percentage points. A positive C means R became more positive.

We check the rates by counting nonbuyers in each original group. If m buyers move from high
to low, group sizes H and L become H minus m and L plus m. The high rate falls by m times
the high nonbuyer count divided by H times (H minus m). The low rate rises by the analogous
quantity using L and (L plus m). We combine these exact fractions and compare with the direct
calculation. Both checks start from the same grouped states.

For each source, the paired standard error is the square root of the sum of squared user
contributions on the percentage-point scale. Within a user
we first combine the signed rate residuals (outcome minus group rate) divided by group size,
across both horizons and definitions. The normal intervals use a Bonferroni adjustment for
{count} primary source contrasts at a family level of 95%. They assume independent users.
We omit this approximation with fewer than 30 state changes in either cohort or zero estimated
variance. This reporting rule cannot guarantee adequate coverage.

We also bound the observed absolute C. In each cohort let K be the number of keys changing state.
For each of its four high or low rates under Full or Pre, the absolute change cannot exceed
K divided by the original group size, since only those keys can change their contribution.
Summing these eight bounds and multiplying by 100 gives a ceiling for this sample, not a population interval.

States encode both purchase and threshold status. State 0 is a low nonbuyer, 1 a low buyer
and 2 a high nonbuyer. State 3 is a buyer high on both definitions. State 4 is a buyer high
only on Full. We hold each possible type of change at its earlier state in turn, leaving all
other keys at their later states. Influence is C minus this recalculated value. These post hoc
diagnostics need not add up. No user is removed.

We repeat the comparison at alternative thresholds where specified and with the first observed
key per user (file order breaks ties) or every eligible key. We also draw a key uniformly within
each user, with users fixed. Draw quantiles describe key choice, not a confidence interval.
NA indicates an empty rate group or an unavailable estimate."""


def results(src, result, plan):
    x = result
    short, long = plan["days"]
    lines = [f"### {prose(src['label'])}", "",
             f"{x['rows']:,} rows were read. We dropped {x['missing']:,} rows missing either identifier, "
             f"including {x['missing_purchases']:,} purchase rows. The entry cohorts contain "
             f"{x['keys']:,} eligible keys and {x['users']:,} distinct user IDs.", "",
             "Each entry gives buyers over the group total.", "",
             "| Day | Cohort | Rule | High | Low |",
             "|---:|:---|:---|---:|---:|"]
    for day, window in zip(plan["days"], x["windows"], strict=True):
        for m in (0, 1):
            for name, mode in zip(("Full", "Pre"), window["rates"], strict=True):
                ratios = [f"{y}/{n}" for y, n in mode[m]]
                lines.append(f"| {day} | {'AB'[m]} | {name} | " + " | ".join(ratios) + " |")
    lines += ["", "| Day | D Full | D Pre | R |", "|---:|---:|---:|---:|"]
    for day, window in zip(plan["days"], x["windows"], strict=True):
        lines.append(f"| {day} | {num(window['full'])} | {num(window['pre'])} | {num(window['r'])} |")
    interval = x["interval"]
    precision = (f"The paired interval extends from {num(interval[0])} to {num(interval[1])}."
                 if interval else "We withhold the normal interval under the reporting rule.")
    lines += ["", f"**C = {num(x['c'])} points.** {precision} From {short} to {long} days, "
              f"{x['changed'][0]:,} keys changed state in A and {x['changed'][1]:,} in B. "
              f"The observed count ceiling is {x['cap']:.4f} points.", "",
              "| Change | A | B | C held | Influence |", "|:---|---:|---:|---:|---:|"]
    for row in x["transitions"]:
        lines.append(f"| {transition(row)} | {row['n'][0]} | {row['n'][1]} | "
                     f"{num(row['held'])} | {num(row['influence'])} |")
    lead = x["leading"]
    if lead:
        size = sum(lead["n"])
        lines += ["", f"The largest estimable absolute influence comes from {size:,} "
                  f"{'key' if size == 1 else 'keys'} changing classification from "
                  f"“{DESCRIPTIONS[lead['before']]}” to “{DESCRIPTIONS[lead['after']]}”."]
    grid = ", ".join(f"{k} views ({num(c)})" for k, c in zip(plan["thresholds"], x["thresholds"], strict=True))
    draw = x["redraw"]
    lines += ["", f"Threshold checks for C gave {grid}. Using the first key gave {num(x['first'])} "
              f"and using all keys gave {num(x['every'])}. Of {draw['draws']:,} within-user draws "
              f"(seed {SEED}), {draw['valid']:,} had defined rates and {draw['positive']:,} were positive "
              "above a numerical tolerance of 1e-10 points."]
    if draw["quantiles"]:
        lines[-1] += " The 2.5%, 50% and 97.5% quantiles were " + ", ".join(map(num, draw["quantiles"])) + "."
    return "\n".join(lines)

def article(data, analyses, text=None):
    plan = data["plan"]
    refs = plan["references"]
    title = "Purchase gaps across follow-up windows"
    if text:
        model.validate_response(text, AUTHOR)
        for key, value in text.items():
            def marker(match, section=key):
                if section != "related_work" or not 1 <= int(match[1]) <= len(refs):
                    raise ValueError("Unknown reference in the article")
                return ""
            if re.search(r"\d", re.sub(r"\[([0-9]+)\]", marker, value)):
                raise ValueError("Unexpected numeric assertion outside the computed results")
        title = prose(text["title"])
    pairs = list(zip(plan["sources"], analyses, strict=True))
    short, long = plan["days"]
    summary = (f"We compared the purchase-rate gap between users with at least {plan['thresholds'][0]} views "
               f"and those with fewer across two entry cohorts. We measured how extending follow-up from "
               f"{short} to {long} days changed the sensitivity of this comparison to counting only "
               "views before purchase. We denote that change by C. ")
    summary += " ".join(headline(prose(src["label"]), x) for src, x in pairs)
    sections = ["---\npapersize: a4\ngeometry: margin=24mm\n---", "# " + title, "## Abstract"]
    if text:
        sections.append(prose(text["motivation"]) + " " + summary + " " + prose(text["takeaway"]))
    else:
        sections.append(summary)
    sections += ["## Research question", prose(data["question"])]
    if text:
        sections.extend([prose(text["introduction"]), "## Prior work", prose(text["related_work"])])
    sections += [methods(plan, len(pairs)), "## Results"]
    sections.extend(results(src, x, plan) for src, x in pairs)
    if text:
        sections += ["## Discussion", prose(text["interpretation"]), "## Limitations", prose(text["limitations"]),
                     "## Conclusion", prose(text["conclusion"])]
    sections += ["## Reproduction and scope",
                 "The companion counts.json records the plan, input digests and grouped states. "
                 "For a new project run event_prepare.py with the project and --plan followed by the plan path. "
                 "Then run events.py run with the project. To replay the analysis from grouped states run "
                 "events.py verify with the project and --replay. No identifiers are needed for this replay. "
                 "This exploratory report does not establish causality or independent replication."
                 + (" Codex assisted with the narrative. Think Tank calculated the tables." if text else "")]
    if refs:
        sections.append("## Sources")
        for i, ref in enumerate(refs, 1):
            prefix, _, url = ref.rpartition(" ")
            if re.fullmatch(r"https://[\w./:#-]+", url):
                sections.append(f"[{i}] {prose(prefix)} [Source]({url})")
            else:
                sections.append(f"[{i}] {prose(ref)}")
    return "\n\n".join(sections) + "\n"


def prompt(data, analyses, text=None):
    return "\n\n".join((model.RULES, REFEREE if text else INSTRUCTIONS, "DATA",
                         json.dumps({"article": article(data, analyses, text)}, ensure_ascii=False)))


def critique(answer):
    model.validate_response(answer, REVIEW)
    return (f"# 독립 AI 심사 · {answer['verdict']}\n\n{prose(answer['assessment'])}\n\n"
            f"## 근거 대조\n\n{prose(answer['evidence'])}\n\n## 필요한 수정\n\n{prose(answer['revisions'])}\n")
