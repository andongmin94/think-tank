"""Post hoc mechanism checks for frozen paired event studies. Reuse, never rerank, the earlier samples."""
from collections import Counter
from fractions import Fraction
from math import isclose
from pathlib import Path

from _publication_files import digest_file, ensure_unlinked
from journal_values import interval, number, ratio, require, table
import study
import study_holdout as holdout
import study_linkage as linkage
import study_opportunities as opportunities


def validate(cfg):
    require(set(cfg)=={"study","plan"} and all(Path(x).is_absolute() for x in cfg.values()),
            "Select a completed event study and its external plan")
    root=Path(cfg["study"])/"study"
    files={"plan":Path(cfg["plan"]), **{n:root/n for n in ("registration.json","validation.json","reassess.json")}}
    for path in files.values():
        ensure_unlinked(path)
    return {k:digest_file(f) for k,f in files.items()}


def measure(cfg, root):
    result = study.execute(Path(cfg["study"]),"verify",plan=Path(cfg["plan"]))
    require(result["audit"]["adapter_current"] and result.get("review") and "paired_counts" in result,
            "Verify the external comparison and its paired aggregate records first")
    reg = study.read(Path(cfg["study"])/"study"/"registration.json")
    original = study.read(Path(cfg["study"])/"study"/"validation.json")
    return dict(cohorts=result["cohorts"],samples=result["paired_counts"],
                coverage=reg["spec"]["description"],matches=original["matches"],
                prior=original["sample"]["prior"],rejected=original["sample"]["excluded"])


def split_margin(a,b):
    """Exact decomposition of a change into new movers and changing weight per mover."""
    def terms(row):
        low, buyers, high, positive, moved = row["states"]
        h,l = high+positive, low+buyers
        if not (h and l):
            return None
        w = -100*(Fraction(high,h*(h+moved))+Fraction(low,l*(l+moved)))
        require(isclose(float(w*moved),row["shift"],abs_tol=1e-11),"Invalid margin shift")
        return moved,w
    u,v=terms(a),terms(b)
    if u is None or v is None:
        return None
    m,w=u
    n,z=v
    return (n-m)*(w+z)/2,(z-w)*(m+n)/2


def mechanism(margins, delta):
    parts = [Fraction(),Fraction()]
    for j in range(0,8,2):
        changes = split_margin(margins[j], margins[j+1])
        if changes is None:
            require(delta is None,"Undefined paired margin")
            return None,None
        sign = 1 if j in (0,6) else -1
        for k,v in enumerate(changes):
            parts[k]+=sign*v
    require(isclose(sum(parts),delta,abs_tol=1e-10),"Mechanism disagrees with the measured contrast")
    return tuple(map(float,parts))


def analyze(cfg, records):
    def label(x):
        return f"{x['name']} ({x['period'].lower()})"
    plan=records["cohorts"]
    focus, contributions, movements, trajectories, changes, horizons, joint = [],[],[],[],[],[],[]
    diagnostics, notes = [],[]
    for x in records["samples"]:
        title=label(x)
        pairs=x["pairs"]
        full,limited=Counter(),Counter()
        for m,a,b,c,d,n in pairs:
            full[m,a,b]+=n
            limited[m,c,d]+=n
            joint.append([title,"AB"[m],a,b,c,d,n])
        s = linkage.compare(pairs,full,limited)
        require(s["changed"]<=x["gaps"]<=s["units"],"Invalid gap frequency")
        boot = opportunities.contributions(s)
        contrast = s["exposure_only"]-s["outcome_only"] if s["exposure"] is not None else None
        difference = interval(boot["difference"])
        cells=opportunities.margins(pairs)
        movers,weight = mechanism(cells,s["delta"])
        days=x["days"]
        focus.append([title,f"{days[0]}/{days[1]}",s["units"],x["gaps"],s["changed"],number(s["delta"]),interval(s["bootstrap"])])
        contributions.append([title,number(s["exposure"]),number(s["outcome"]),number(contrast),difference])
        movements.append([title,number(s["full"]),number(s["limited"]),number(movers),number(weight)])
        horizons.append([title,*x["boundaries"],*days,x["minutes"]])
        changes.append([title,interval(boot["exposure"]),interval(boot["outcome"]),number(s["exposure_only"]),
                        number(s["outcome_only"]),(s["bootstrap"] or {}).get("valid",0),
                        (boot["difference"] or {}).get("valid",0)])
        for cell in cells:
            trajectories.append([title,cell["rule"],cell["group"],days[cell["time"]],*cell["states"],
                                 cell["crossings"],*[ratio(*c) for c in cell["cells"]],number(cell["shift"],8)])
        if x["period"]=="Earlier":
            notes.append(f"The earlier external comparison in {x['name']} had {x['gaps']:,} eligible gaps "
                         f"and a signed change of {number(s['delta'])} points.")
        if x["period"]=="Holdout" or (x["period"]=="Original" and x["name"]==plan["target"]):
            conditions=dict(direction=plan["direction"], dominant=plan["dominant"], source=x["name"])
            checked=holdout.checks(conditions,dict(s,days=days))
            deletions=opportunities.single_deletions(dict(s,days=days),conditions)
            require(deletions is not None,"Undefined target contrast")
            diagnostics.append([title,*[number(z,4) for z in deletions["span"]],*deletions["flips"],*deletions["missing"]])
            if x["period"]=="Holdout":
                holdout_name=x["name"]
                sign, majority=[str({True:"met",False:"missed"}[p["met"]]) for p in checked]
                results = (f"In {x['name']}, {x['gaps']:,} of {s['units']:,} selected keys had a qualifying gap "
                           f"and {s['changed']} changed classification. The signed change was {number(s['delta'])} "
                           f"percentage points (paired range {interval(s['bootstrap'])}). The directional criterion "
                           f"was {sign} and the joint criterion was {majority}.")
                rolling=[]
                for idx in (0,2,4,6):
                    a,b=cells[idx:idx+2]
                    rolling.append([a["rule"].capitalize(),a["group"],a["crossings"],
                                    ratio(*a["cells"][0]),ratio(*b["cells"][0]),
                                    ratio(*a["cells"][2]),ratio(*b["cells"][2])])
                flips=deletions["flips"]
                holdout_summary = (f"In {x['name']} the contribution from exposure was {number(s['exposure'])} "
                     f"points and that from outcome ascertainment was {number(s['outcome'])}. The paired interval "
                     f"for their difference was {difference}. Out of {s['units']:,} one-at-a-time omissions, "
                     f"{flips[0]} changed the directional decision and {flips[1]} changed the joint decision.")
                weight_summary = (f"The difference attributable to the change in mover counts was {number(movers)} "
                                  f"points. The change in their weights contributed {number(weight)} points.")
                holdout_audit = f"{x['name']} · 방향 {sign} · 동시 조건 {majority} · 기여 차이 {number(contrast)}%p"
            else:
                origin = (f"In {x['name']}, the change was {number(s['delta'])} percentage points. "
                          f"The difference between exposure and outcome contributions was {number(contrast)} "
                          f"points (paired range {difference}).")
    require(len(diagnostics)==2,"A reference sample and an external comparison are required")
    days=next(r["days"] for r in records["samples"] if r["period"]=="Holdout")
    gap=linkage.gap(next(r["minutes"] for r in records["samples"] if r["period"]=="Holdout"))
    overlap="overlapped" if plan["overlap"] else "did not overlap"
    direction="negative" if plan["direction"]=="decrease" else "positive"
    methods=[
        "The study unit is a recorded ID and one selected key in a data source. Entry is the first "
        "recorded event on the key in the available files. A and B are the earlier and later entry "
        "cohorts. We used half-open entry intervals in UTC. We selected the eligible key with the "
        "smallest SHA-256 digest of the recorded ID, a vertical bar and the key code. The key and its "
        "entry time were fixed across observation rules. A code can recur across visits. We do not "
        "assert continuity of activity or that IDs correspond uniquely to people.",
        f"At each horizon, high exposure requires at least {plan['threshold']} events of type {plan['view']}. "
        f"The outcome is the occurrence of {plan['outcome']}. The primary windows extend from entry up to "
        f"but excluding {days[0]} and {days[1]} days. Full counts all exposures. Pre counts only those "
        "strictly before the first outcome, excluding ties. We computed the difference between outcome "
        "percentages in the high and low groups. The Pre difference minus the Full difference is the "
        "shift for one cohort and one window. Subtract the shift for A from that for B, then subtract "
        "the shorter-window contrast from the longer one, to obtain C in percentage points.",
        f"We compared continuous linkage (U) to ending observation immediately before the first returning "
        f"event after at least {gap} of inactivity on the same key (G). A gap counts only if the returning "
        "event is inside the longer window. The signed change J is C under G minus C under U. We also "
        "stopped only exposure counting (E) or only outcome ascertainment (O) at the same cutoff. "
        "After stopping outcome ascertainment we continued to count exposures. The exposure contribution "
        "averages E minus U and G minus O, with letters denoting values of C. The outcome contribution "
        "averages O minus U and G minus E. Thus they sum to J and their difference equals E minus O. "
        "The interaction is shared equally. This allocation describes measurement, not causal mediation.",
        "For a second accounting of J, let m denote the count moving from high to low under Pre. "
        "These are outcome-positive keys. Let h and l be the final high count and initial low count, "
        "respectively, and a and b the non-outcome counts in those groups. The percentage-point shift is "
        "m times w, where w = −100 {a/[h(h + m)] + b/[l(l + m)]}. This follows by subtracting the two "
        "outcome fractions before and after reclassification in each group. From the shorter to the "
        "longer window the product changes by the change in m times mean w plus the change in w times "
        "mean m. Applying the same cohort and linkage subtractions gives two terms summing exactly to J. "
        "The weight can change even if the number of movers stays fixed.",
        f"The external prediction required a strictly {direction} J. A joint criterion additionally required "
        f"the {plan['dominant']} contribution to have that sign and exceed half the magnitude of J in "
        "that direction. These checks were locally recorded in the earlier evaluation before computing "
        "its external estimates. The present mechanism decomposition and paired comparison between "
        "contributions were devised after those results. Shared dates, shorter horizons and exploratory "
        "pooling were kept separate. Pooling follows all eligible keys of the same ID after fixed entry.",
        records["coverage"],
        f"The {holdout_name} sample followed the original source calendar and {overlap} the earlier "
        f"external calendar. Exact comparison to previous files found {records['matches']:,} matching IDs. "
        f"A further screen covered {records['prior']:,} IDs seen before cohort entry opened in the new archive. "
        f"We excluded {records['rejected']:,} candidate IDs with a prior record, including returning keys. "
        "Zero overlap of identifier strings across systems cannot establish independence of persons.",
        "We resampled IDs within each cohort with replacement, keeping each ID's joint states across "
        "both horizons and all observation rules together. For each pointwise range we used 3,000 draws "
        "with seed 14371 and the nearest 2.5th and 97.5th percentile ranks. We used paired differences "
        "within draws. Constant statistics and those defined in fewer than 95% of draws have no reported "
        "range. The ranges assume independent units within cohorts, do not adjust for multiple comparisons "
        "and can be unstable for rare cells. The single-deletion exercise fixes all other keys. "
        "S1 File gives dates, cells, deletion diagnostics, and further details on excluded observations."]
    tables=[
        table("Gap opportunities, affected keys and signed changes in percentage points",
              ["Sample","Days","Keys","Gaps","Changed","J","Paired 95%"],focus,
              "Changed counts distinct keys with a different state at either horizon. The earlier and "
              "exploratory rows share IDs. Only the exploratory row pools keys. Holdout denotes the new source."),
        table("Contributions of the two observation rules to the signed change",
              ["Sample","Exposure","Outcome","Difference","Paired 95%"],contributions,
              "All entries are percentage points. The range concerns exposure minus outcome on paired draws."),
        table("Decomposition by the number and weight of movers",
              ["Sample","U","G","Count term","Weight term"],movements,
              "The two terms sum to G minus U before rounding. Weight includes group sizes and non-outcome counts."),
        table(f"Outcome counts and denominators among high-exposure keys in {holdout_name}",
              ["Rule","Group","Late","Full short","Full long","Pre short","Pre long"],rolling,
              "Late counts keys below the threshold with an outcome at the first horizon that reached "
              "the threshold at or after the outcome by the second horizon. Fractions give outcome-positive keys over group size.")]
    supplement=[
        table("Entry cohorts",["Source","Start UTC","Split UTC","End UTC","Short days","Long days","Gap minutes"],horizons,
              "End is exclusive for new entries."),
        table("Deletion sensitivity",["Source","Min J","Max J","Sign flips","Joint flips","Undefined sign","Undefined joint"],
              diagnostics,"Both criteria are retrospective for the reference case. Ranges are extrema after omitting one ID."),
        table("Paired component ranges and single cutoff contrasts",
              ["Source","Exposure 95%","Outcome 95%","E","O","J valid","Difference valid"],changes,
              "Ranges are pointwise percentiles. E and O are single-rule values of C."),
        table("Shifts by cohort",["Source","Rule","Cohort","Days","State 0","State 1","State 2","State 3","State 4",
              "Late","High full","Low full","High pre","Low pre","Shift"],trajectories,
              "State order is low without outcome, low with outcome, high without outcome, high reaching the threshold "
              "before the outcome, and high reaching it at or after the outcome. Late denotes 1 to 4 under this rule."),
        table("Paired state counts",["Source","Cohort","U short","U long","G short","G long","Count"],joint,
              "Zero cells omitted. Keep each row together for resampling. States follow the definition in Shifts by cohort.")]
    return dict(abstract=origin+" "+results, methods=methods, tables=tables,
                results=[*notes,holdout_summary,weight_summary],supplement=supplement,
                checks=["The two stream allocations and the two mover terms each reconcile to the signed change.",
                        "All conclusions are about fixed records. The original store has no fully later test at the same horizons."],
                audit=[f"대응 표본 {len(focus)}개 · 집계 상태 {len(joint)}행 · 두 방식의 분해 일치",holdout_audit])
