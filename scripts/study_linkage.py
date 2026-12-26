"""Paired comparisons of event-linkage rules on fixed units, keys and entry cohorts."""
from collections import Counter
from fractions import Fraction

import _event_analysis as event
from _event_paper import prose
import _study_stats as stats
from _publication_files import digest_file, ensure_unlinked
from autoresearch import digest
import study_replication as rep
import study_revision as revision
from study_prepare import write


def load(previous, raw, observations):
    """Resolve native studies, their disjoint follow-ups and their later entry checks."""
    folder = previous / "study"
    if (folder/"observations.json").is_file():
        return observations(previous, raw, offline=True), folder, folder, []
    reg = rep.checked(folder / "registration.json")
    if "previous" in reg["spec"]:
        linked, obs, base = revision.parent(previous, reg)
        revision.load(previous, reg, linked, obs, raw)
        evidence = linked/"study"
    else:
        obs, base = rep.load(previous, raw)
        evidence = folder
    samples = rep.checked(evidence/"validation.json")["samples"]
    return obs, base, evidence, samples


def input_files(previous, evidence, base):
    paths = {}
    for key, folder, names in [
        ("analysis", base, ("observations.json","analysis.json","literature.json","counts.md")),
        ("sources", evidence, ("fulltext.json","registration.json","validation.json","review.json","followup.json")),
        ("previous", previous/"study", ("registration.json","validation.json","paper.md","reassess.request.json",
                                        "reassess.json","counts.md"))]:
        for name in names:
            file = folder/name
            ensure_unlinked(file)
            if file.exists():
                paths[key+"/"+name] = digest_file(file)
    return paths


def hybrid(full, limited):
    """States with only exposure stopped and only outcome stopped, respectively.

    State 3 requires that the exposure threshold came first, state 4 that the
    outcome came first or tied. A retained event precedes a removed event.
    """
    if limited == full:
        return full, full
    if limited == 0:
        return int(full in (1,3,4)), 2*int(full>=2)
    if (full, limited) == (3,2):
        return 3, 2
    if (full, limited) == (4,1):
        return 1, 4
    raise ValueError("The limited observations cannot be a prefix of these events")


def contrast(table):
    """Compute the signed contrast as a rational number, preserving exact zeros."""
    total = Fraction()
    for t in (False, True):
        for group, counts in enumerate(event.marginal(table, t)):
            for pre in (False, True):
                (y, h), (z, low) = event.cells(counts, pre)
                if not h or not low:
                    return None
                sign = (1 if t else -1)*(1 if group else -1)*(1 if pre else -1)
                total += sign*(Fraction(y,h)-Fraction(z,low))
    return total*100


def compare(pairs, base, limited, *, bootstrap=True):
    joint = Counter()
    tables = [Counter() for _ in range(4)]
    changed = 0
    for m, a, b, x, y, n in pairs:
        if (m,a,b,x,y) in joint or type(n) is not int or n <= 0:
            raise ValueError("Invalid paired linkage cell")
        joint[m,a,b,x,y] = n
        e, o = hybrid(a,x)
        f, p = hybrid(b,y)
        for tab, (first,last) in zip(tables, ((a,b),(e,f),(o,p),(x,y)), strict=True):
            tab[m,first,last] += n
        if (a,b) != (x,y):
            changed += n
    if tables[0] != base or tables[3] != limited:
        raise ValueError("The linkage rules changed the reference observations")
    for tab in tables:
        event.table([[*k,n] for k,n in tab.items()])
    c, e, o, g = map(contrast, tables)
    delta = direction = None
    if c is not None and g is not None:
        delta = g-c
        direction = ("both zero" if not c and not g else "to zero" if not g else
                     "from zero" if not c else "reversed" if c*g < 0 else "same sign")
    # Average the signed changes from introducing each restriction in either order.
    exposure = outcome = None
    if None not in (c,e,o,g):
        exposure = ((e-c)+(g-o))/2
        outcome = ((o-c)+(g-e))/2
        if exposure + outcome != delta:
            raise ValueError("Paired decomposition is inconsistent")
    def signed(draw):
        uncut, clipped = Counter(), Counter()
        for stratum in draw:
            for (m,a,b,x,y),n in stratum.items():
                uncut[m,a,b] += n
                clipped[m,x,y] += n
        return stats.fast_c(stats.cohort_strata(clipped)) - stats.fast_c(stats.cohort_strata(uncut))
    strata = stats.cohort_strata(joint)
    boot = None
    if bootstrap and delta is not None and min(s.total() for s in strata)>=2:
        if abs(signed(strata)-float(delta)) > 1e-9:
            raise ValueError("The signed contrast failed the rate check")
        boot = stats.resample(strata, signed)
    scores = {key: None if val is None else float(val) for key,val in
              zip(("full","exposure_only","outcome_only","limited","delta","exposure","outcome"),
                  (c,e,o,g,delta,exposure,outcome), strict=True)}
    return dict(**scores, direction=direction or "undefined", bootstrap=boot, units=joint.total(), changed=changed,
                pairs=pairs)


def differences(obs, rows, samples):
    plan = obs["plan"]
    validation = obs.get("validation")
    gap = validation["spec"]["replication"]["gap_minutes"] if validation else plan["gaps_minutes"][0]
    checks = []
    for src, result in zip(obs["sources"],rows,strict=True):
        for minutes, pairs in zip(plan["gaps_minutes"],src["episodes"],strict=True):
            clipped = Counter()
            for m,_,_,x,y,n in pairs:
                clipped[m,x,y] += n
            checks.append(dict(name=result["label"], period="Original", days=plan["data"]["days"],
                               minutes=minutes, focal=minutes==(gap if gap in plan["gaps_minutes"]
                                                               else plan["gaps_minutes"][0]),
                               **compare(pairs, event.table(src["selected"][0]), clipped)))
    if validation:
        extra = validation.get("extension")
        cases = [(r, src["pairs"], "Secondary" if r["secondary"] else "Later")
                 for r,src in zip(validation["results"],samples,strict=True)]
        if extra:
            cases.append((extra["row"],extra["pairs"],"Internal" if extra["mode"]=="archive" else "Further"))
        for r,pairs,period in cases:
            checks.append(dict(name=r["label"],period=period,days=r["days"],minutes=gap,focal=True,
                               **compare(pairs,event.table(r["original"]["counts"]),
                                         event.table(r["restricted"]["counts"]))))
    return dict(gap=gap, checks=checks)


def freeze(project, previous, obs, base, evidence, create):
    """Save only the comparison specification and digests. No copies of earlier analyses."""
    path = project/"study"/"linkage.json"
    ensure_unlinked(path)
    record = dict(previous=str(previous), question=obs["question"], files=input_files(previous,evidence,base),
                  result=digest(obs["linkage"]))
    # Previously reviewed papers must reproduce the exact text in their receipts.
    saved = None if create else rep.checked(path)
    if create or "notation" in saved:
        record["notation"] = obs["linkage_symbol"] = "J"
    if create:
        path.parent.mkdir(exist_ok=True)
        write(path, dict(record, sha256=digest(record)))
    elif saved != dict(record, sha256=digest(record)):
        raise ValueError("Linked inputs, results or question changed")


def focal(obs):
    return [x for x in obs["linkage"]["checks"] if x["focal"]]


def number(value):
    if value is None:
        return "NA"
    if value == 0:
        return "0"
    return f"{value:+.4f}" if abs(value)>=0.00005 else f"{value:+.3g}"


def gap(minutes):
    if minutes%1440:
        return f"{minutes} min"
    return "1 day" if minutes==1440 else f"{minutes//1440} days"


def summaries(obs):
    from study_counts import crossing_check
    stages = dict(Original="원자료", Later="후속", Secondary="보조", Internal="내부", Further="새 자료",
                  Holdout="기간 분리 검증", Exploratory="사후 탐색 · ID 안의 키 통합", Earlier="직전 외부 검증")
    lines = []
    for x in focal(obs):
        days = x["days"]
        lines.append(f"{stages[x['period']]} {x['name']} · {days[0]}일과 {days[1]}일 · "
                     f"{x['minutes']:,}분 공백 · 상태 변경 {x['changed']:,}/{x['units']:,}개")
        if "gaps" in x:
            from study_opportunities import bounds, margins
            lines.append(f"공백 경험 {x['gaps']:,}개 중 분류 변경 {x['changed']:,}개 · "
                         f"동일 ID 재표집 95% 범위(%p) · 노출 {bounds(x['components']['exposure'])} · "
                         f"결과 {bounds(x['components']['outcome'])}".replace("withheld","산출 보류").replace(" to ","~"))
            difference = None if x["exposure"] is None else x["exposure"] - x["outcome"]
            paired = bounds(x["components"]["difference"]).replace("withheld","산출 보류").replace(" to ","~")
            lines.append(f"노출 기여 − 결과 기여 {number(difference)}%p · 같은 표본에서 계산한 95% 범위 {paired}")
            if x["period"] in ("Original", "Holdout"):
                cells = margins(x["pairs"])
                for start, label in ((0, "계속 연결"), (4, "공백 적용")):
                    parts = []
                    for m in (start, start+2):
                        a,b = cells[m:m+2]
                        counts = ["{:,}/{:,}".format(*v["cells"][0]) for v in (a,b)]
                        parts.append(f"{a['group']} {counts[0]} → {counts[1]} (1→4 전이 {a['crossings']:,}개)")
                    lines.append(label + " · 고노출 결과 수/전체 · " + " · ".join(parts))
            if x.get("deletions"):
                d = x["deletions"]
                lines.append(f"한 ID씩 제외한 사후 검산 · 방향 판정 변경 {d['flips'][0]:,}개 · "
                             f"기여분 포함 판정 변경 {d['flips'][1]:,}개 · "
                             f"각 판정 불가 {d['missing'][0]:,}개와 {d['missing'][1]:,}개")
        lines.append(f"계속 연결 {number(x['full'])} → 둘 다 중단 {number(x['limited'])}%p · "
                     f"차이 {number(x['delta'])}%p · 노출만 중단 {number(x['exposure_only'])}%p · "
                     f"결과만 중단 {number(x['outcome_only'])}%p")
        if obs.get("linkage_symbol"):
            bounds = (x["bootstrap"] or {}).get("interval")
            limit = f"{number(bounds[0])}~{number(bounds[1])}%p" if bounds else "구간 산출 보류"
            lines.append(f"J의 ID 대응 95% 범위 {limit} · 절댓값 변화 {number(magnitude(x))}%p · "
                         f"노출 기여 {number(x['exposure'])}%p · 결과 기여 {number(x['outcome'])}%p")
    v = obs.get("validation", {})
    if v.get("extension"):
        check = crossing_check(v["extension"])
        if check:
            lo,hi = check["bounds"]
            sensitivity = any(t[-1] != check["met"] for t in check["changes"])
            lines.append(f"본문에 포함한 전이율 차이의 보수적 95% 구간 {number(lo)}~{number(hi)}%p · "
                         + ("한 건으로 방향 판정이 바뀝니다." if sensitivity else "한 건 변경에도 판정이 유지됩니다."))
    return lines


def magnitude(x):
    if x["delta"] is not None:
        return abs(x["limited"])-abs(x["full"])


def findings(obs):
    """Summarize every prespecified check, including undefined estimates and failed predictions."""
    sentences = []
    ext = obs.get("validation",{}).get("extension")
    for x in focal(obs):
        name = prose(x["name"])
        period = x["period"]
        if period in ("Earlier","Holdout"):
            import study_holdout
            case = obs["opportunities"]["earlier"] if period=="Earlier" else obs["holdout"]
            if "opportunities" in obs:
                spec = case["reg"]["spec"]
                a,b = ({True:"met",False:"missed",None:"undefined"}[c["met"]] for c in case["checks"])
                extra = " No selected key spanned the gap." if not case["gaps"] else ""
                sentences.append(f"In {name}, J was {number(x['delta'])}. The predicted {spec['direction']} "
                                 f"was {a} and the joint criterion for a majority contribution from "
                                 f"{spec['dominant']} was {b}."+extra)
            else:
                sentences.append(study_holdout.finding(case,x))
            continue
        if not ext or period in ("Original","Exploratory"):
            continue
        stage = ext["mode"] if period in ("Internal","Further") else "prior"
        conditions = []
        for check in ext["checks"]:
            if check["stage"] != stage or check["label"] != x["name"]:
                continue
            phrase = {"negative":"negative C", "positive":"positive C",
                      "earlier_higher":"a higher late crossing rate in the earlier cohort",
                      "attenuation":"a smaller absolute C after restriction"}.get(check["rule"],check["en"])
            if "opportunities" in obs:
                conditions.append(phrase + {True:" held",False:" failed",None:" was undefined"}[check["met"]])
            else:
                conditions.append(phrase + {True:" was observed",False:" was not observed",None:" was undefined"}[check["met"]])
        if conditions:
            a,b=x["days"]
            sentences.append(f"In {name} ({period.lower()}, {a} and {b} days), "+", and ".join(conditions)+".")
        if stage=="archive":
            sentences.append(f"With overlapping dates, the signed change was {number(x['delta'])} "
                             f"and the change in absolute C was {number(magnitude(x))} points.")
    return " ".join(sentences)


def abstract(obs):
    data = obs["plan"]["data"]
    a,b = data["days"]
    items = [f"We held the selected record keys and entry cohorts fixed. C measures how extending "
             f"follow-up from {a} to {b} days changes the sensitivity of the between-cohort rate comparison "
             f"to excluding {prose(data['view'])} events at and after the first {prose(data['purchase'])}. "
             "We compared continued linkage with ending observation at an inactivity gap. "
             "These exploratory comparisons use percentage points."]
    if obs.get("linkage_symbol"):
        items = [f"We held keys and cohorts fixed. C measures how extending follow-up from {a} to {b} days "
                 "changes the sensitivity of a between-cohort rate contrast to excluding exposures at "
                 "and after the first outcome. J is gap-limited minus unrestricted C in percentage points."]
        for x in focal(obs):
            if x["period"]=="Original":
                items.append(f"In {prose(x['name'])} (gap of {gap(x['minutes'])}), J was {number(x['delta'])}, "
                             f"including {number(x['exposure'])} allocated to exposure.")
                if "opportunities" in obs and x["name"]==obs["holdout"]["reg"]["spec"]["target"]:
                    from study_opportunities import bounds
                    items.append(f"Paired 95% ranges were {bounds(x['components']['exposure'])} for exposure "
                                 f"and {bounds(x['components']['outcome'])} for outcome ascertainment.")
        items.append(findings(obs))
        if "opportunities" in obs:
            current = next(x for x in focal(obs) if x["period"]=="Holdout")
            items.append(f"In the new sample {current['gaps']:,} of {current['units']:,} keys had a "
                         f"qualifying gap and {current['changed']:,} changed classification. Only the "
                         "original normal intervals adjust across sources. ID bootstrap ranges are "
                         "pointwise. Key reselection measures sensitivity within fixed IDs.")
        return " ".join(items).strip()
    for x in focal(obs):
        if x["period"] == "Original":
            items.append(f"In {prose(x['name'])}, stopping both streams after a gap of {gap(x['minutes'])} "
                         f"changed C from {number(x['full'])} to {number(x['limited'])}. Stopping only "
                         f"exposure gave {number(x['exposure_only'])} and stopping only outcome ascertainment "
                         f"gave {number(x['outcome_only'])}.")
    ext = obs.get("validation", {}).get("extension")
    if ext:
        from study_counts import crossing_check
        check = crossing_check(ext)
        sample = "internal" if ext["mode"]=="archive" else "additional"
        r = ext["row"]
        a,b = r["original"]["buyers"]
        n,m = r["original"]["at_risk"]
        if check:
            lo,hi = check["bounds"]
            items.append(f"In the {sample} {prose(r['label'])} check, late threshold crossings among "
                         f"initially low-exposure cases numbered {a}/{n} and {b}/{m}. The conservative "
                         f"95% interval for the rate difference was {number(lo)} to {number(hi)}.")
    return " ".join(items)


def methods(obs):
    symbol = obs.get("linkage_symbol","D")
    info = obs["linkage"]
    common = info["gap"] in obs["plan"]["gaps_minutes"]
    why = (f"We report {gap(info['gap'])} in detail because it was already used in the follow-up. "
           if common and "validation" in obs else
           "We show the first configured limit for the original observations and the recorded limit "
           "for any subsequent comparisons. ")
    return ["### Changing linkage while holding observations fixed",
            "We formulated this question after seeing the earlier analyses. "+why+
            "All available limits are shown. None was selected as optimal. A gap is measured between "
            "successive records on the selected key. The event ending the first qualifying gap and all "
            f"later events are outside the restricted record. The signed change {symbol} is restricted C minus "
            "unrestricted C. It describes a change in measurement on the same IDs.",
            "We also stop each stream separately. When only exposure stops, the threshold must be reached "
            "before the cutoff but outcome ascertainment continues. When only outcome ascertainment stops, "
            "the outcome must occur before the cutoff but exposure counting continues. We reconstruct "
            "these two rules from the joint states at each horizon. If only one of the two milestones "
            "survives truncation, it preceded the other. If both survive, their order is unchanged. "
            "An outcome tied with the threshold counts as occurring at or before the crossing.",
            "Let U, E, O and G denote C under continued linkage, exposure stopped, outcome stopped "
            f"and both stopped. {symbol} equals G minus U. The exposure contribution averages E minus U and "
            f"G minus O. The outcome contribution averages O minus U and G minus E. Their sum equals {symbol}. "
            "The interaction is G minus E minus O plus U. It describes how much the effect of stopping "
            "one stream depends on the rule for the other. Averaging the two orders splits this interaction "
            "equally. This allocation has no causal interpretation.",
            "For each rule we resampled the joint classifications within entry cohort, retaining the same "
            "IDs across both horizons and both linkage definitions in each draw. The percentile ranges for "
            f"signed {symbol} are pointwise and exploratory. They do not adjust for scanning several gaps. "
            "An exact zero is distinguished from a small rounded estimate. A sign reversal alone need not "
            "be substantively important."]


def results(obs, rows):
    symbol = obs.get("linkage_symbol","D")
    checks = obs["linkage"]["checks"]
    blocks = ["## How the comparison changes with record linkage",
              "Every estimate below is in percentage points. A and B are the earlier and later entry "
              "cohorts. We count an ID as changed if its state differs under U and G at either horizon. "
              "A change in the sign of C means the direction of sensitivity changed. It need not imply "
              "a reversal of either underlying outcome-rate gap."]
    for x in focal(obs):
        a,b = x["days"]
        c,e,o,g = (x[k] for k in ("full","exposure_only","outcome_only","limited"))
        interaction = None if None in (c,e,o,g) else (g-e)-(o-c)
        boot = x["bootstrap"]
        bounds = boot["interval"] if boot else None
        uncertainty = (f"The paired 95% percentile range for {symbol} was {number(bounds[0])} to "
                       f"{number(bounds[1])} ({boot['valid']:,} of {boot['draws']:,} draws defined)."
                       if bounds else "The paired percentile range was withheld.")
        blocks += [f"### {prose(x['name'])} · {x['period']} · days {a} and {b}",
                   f"At a gap limit of {gap(x['minutes'])}, classification changed for "
                   f"{x['changed']:,} of {x['units']:,} IDs. "
                   f"The signed change was {number(x['delta'])}. {uncertainty}",
                   "| Continued | Exposure stopped | Outcome stopped | Both stopped |\n"
                   "|---:|---:|---:|---:|\n| "+" | ".join(number(x[k]) for k in
                    ("full","exposure_only","outcome_only","limited"))+" |",
                   f"The interaction was {number(interaction)} points. Averaging the two orders of "
                   f"restriction assigns {number(x['exposure'])} points to "
                   f"exposure and {number(x['outcome'])} to outcome ascertainment."]
    blocks += ["### Sensitivity across gap limits",
               "The last column compares the sign of G with U. A missing group yields NA. "
               "The limits below apply to the original records. They are correlated choices on the same IDs."]
    for row in rows:
        table = [f"| Gap | Changed | U | G | {symbol} | Direction |","|---:|---:|---:|---:|---:|:---|"]
        for x in checks:
            if x["period"]=="Original" and x["name"]==row["label"]:
                table.append(f"| {gap(x['minutes'])} | {x['changed']} | {number(x['full'])} | "
                             f"{number(x['limited'])} | {number(x['delta'])} | {x['direction']} |")
        blocks += [("### " + prose(row["label"]) if symbol=="J" else f"**{prose(row['label'])}**"),
                   "\n".join(table)]
    if "history" in obs["plan"]:
        blocks.append("### Eligibility is a separate comparison")
        for row in rows:
            h=row["history"]
            blocks.append(f"In the overlapping {prose(row['label'])} restart, removing IDs with earlier "
                          f"activity changed C from {number(h['restarted']['estimate'])} to "
                          f"{number(h['screened']['estimate'])}. This changes the population. It is "
                          f"separate from {symbol}, which fixes the eligible keys.")
    extra = obs.get("validation",{}).get("extension")
    if extra:
        from study_counts import additional_checks
        blocks.extend(["### Evidence from the additional entrants", prose(extra["availability"]),
                       "The additional comparison was planned after earlier estimates were known. "
                       + ("Its IDs are distinct but its observation calendar and files overlap the original "
                          "study. This is an internal check." if extra["mode"]=="archive" else
                          "It uses later files with earlier identifiers excluded.")])
        if obs.get("linkage_symbol"):
            x = next(t for t in focal(obs) if t["period"] in ("Internal","Further"))
            blocks.append(f"The signed change J was {number(x['delta'])} points. The change in absolute C "
                          f"was {number(magnitude(x))} points. A reversal near zero can give these measures "
                          "opposite signs. With sparse transitions even an entirely negative bootstrap "
                          "range for the latter cannot establish attenuation in the population.")
        blocks.extend(additional_checks(extra, embedded=True))
    return blocks


def conclusion(obs):
    v = obs.get("validation",{})
    extra = v.get("extension")
    if obs.get("linkage_symbol"):
        result = findings(obs)
        if "opportunities" in obs:
            result += (" Only the normal intervals for the original C adjust across sources. Paired ID "
                       "ranges are pointwise and key reselection describes sensitivity within fixed IDs.")
        if extra and extra["mode"]=="archive" and (not obs.get("holdout") or
                obs["holdout"]["row"]["label"] != extra["row"]["label"]):
            result += (" Generalization at the original horizons still requires new IDs in a separate "
                       f"observation period for {prose(extra['row']['label'])}.")
        return result
    lines = []
    if extra:
        for row in v["results"]+[extra["row"]]:
            stage = extra["mode"] if row is extra["row"] else "prior"
            tag = {"archive":"Internal","later":"Additional","prior":"Later"}[stage]
            criteria = []
            for check in extra["checks"]:
                if check["stage"] != stage or check["label"] != row["label"]:
                    continue
                desc = {"negative":"a negative C", "positive":"a positive C",
                        "earlier_higher":"a higher late crossing rate in the earlier cohort",
                        "attenuation":"a smaller absolute C under the gap limit"}.get(check["rule"],check["en"])
                criteria.append(desc + {True:" was observed",False:" was not observed",None:" was undefined"}[check["met"]])
            if criteria:
                a,b=row["days"]
                lines.append(f"For {prose(row['label'])} in the {tag.lower()} sample at {a} and {b} days, "
                             + ", and ".join(criteria)+".")
        if extra["mode"] == "archive":
            lines.append("Generalization at the original horizons still requires new IDs in a fully "
                         "separate observation calendar for the internally checked source.")
    return " ".join(lines)


def joint_appendix(obs):
    lines = ["## Appendix. Joint counts for linkage comparisons",
             "Each count represents the same units under both definitions. U and G denote continued and "
             "gap-limited linkage. The first and second state in each pair refer to the shorter and longer "
             "horizons. Zero cells are omitted. The additional entrants are tabulated separately below "
             "when present. For each displayed range resample these counts within group using the four "
             "state columns in lexicographic order."]
    for x in focal(obs):
        if x["period"] in ("Internal","Further"):
            continue
        lines.append(f"### {prose(x['name'])} · {x['period']} · {gap(x['minutes'])}")
        table = ["| Group | U short | U long | G short | G long | IDs |","|:---|---:|---:|---:|---:|---:|"]
        for m,a,b,i,j,n in x["pairs"]:
            table.append(f"| {'AB'[m]} | {a} | {b} | {i} | {j} | {n} |")
        lines.append("\n".join(table))
    return lines

