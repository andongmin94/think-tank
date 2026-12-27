"""Turn recorded measurements into technical reports for the revision and its supplement."""
from collections import defaultdict
from statistics import fmean

import journal_sensitivity as diagnostic
from journal_values import number, require, table


def oscillators(cfg,values,results):
    import journal_oscillators as osc

    groups=defaultdict(list)
    tau=cfg["tolerance"]
    for i,j,_,early,late in values["rows"]:
        system=cfg["systems"][i]
        panel=cfg["windows"][j][0].capitalize()+" "+str(len(system["masses"]))
        groups[panel].append(osc.score(system,early,late))
    challenge=groups["Challenge 3"]
    a,b,*_=osc.counts(challenge,tau)
    def error_count(c):
        if not c["pass_n"]:
            return "no passes"
        return f"{c['errors']} inaccurate distance sets among {c['pass_n']} passes"
    small,large=cfg["sizes"]
    results["abstract"]=(f"We compared {len(values['rows'])} pairs of calculations with nominal basis sizes "
                         f"{small} and {large}. Among {len(challenge)} pairs in the three-body challenge panel, "
                         f"the energy rule gave {error_count(a)}. Adding the virial check gave {error_count(b)}.")
    methods=results["methods"]
    methods.insert(2,
        "We restarted Python random.Random with the assigned integer seed for each three-body calculation, "
        "drawing the logarithms of the widths in pair order. We ranked normalized candidates by the lower "
        "energy in the span of the current ground state and the candidate, using the single-function energy "
        "at the first step. We required the squared residual norm after projection onto the current state "
        "and the squared Cholesky pivot of the augmented overlap matrix each to exceed 1e-10. We accepted "
        "the first admissible candidate in increasing energy order, breaking ties in draw order, and solved "
        "in the full enlarged space by shifted inverse iteration. Growth stopped if all candidates failed. "
        "The retained count defines the three-body rank. Only the two-body solver truncated overlap eigenmodes.")
    methods[4]=(f"An energy pass required increasing retained rank and an absolute energy difference divided by "
                f"the later energy no larger than {tau:g}. The distance screen applied the same limit to the "
                "maximum absolute fractional step across pair lengths, each normalized by its later value. "
                "The virial screen applied it to |1 − 2V/E| using the later energy E and potential V, "
                "the sum of each coefficient times the corresponding mean squared distance. A pass was false "
                "if any later distance had absolute relative error above this limit against its exact value. "
                "Energy accuracy used the signed excess over the exact energy divided by that energy and the "
                "same upper bound. Reference values played no role in the screens.")
    rows=[]
    for label,cases in sorted(groups.items()):
        false=[x for x in cases if x["rank_up"] and x["step"]<=tau<x["radius"]]
        restored=sum(x["scaled"]<=tau for x in false)
        gained=sum(x["scaled"]<=tau<x["radius"] for x in cases)
        lost=sum(x["radius"]<=tau<x["scaled"] for x in cases)
        better=sum(x["scaled"]<x["radius"]-1e-12 for x in false)
        rows.append([label,len(cases),gained,lost,len(false),better,restored])
        require(len(false)==osc.counts(cases,tau)[0]["errors"] and restored<=gained,
                "Dilation and energy screens disagree")
    results["supplement"].append(table("Accuracy transitions under dilation",
        ["Panel","Total","Gained","Lost","False","Improved","Recovered"],rows,
        "Gained and Lost count transitions into and out of distance tolerance among all later states. "
        "False counts inaccurate energy passes. Improved and Recovered restrict attention to these passes "
        "and count error decreases beyond 1e-12 and entries into tolerance, respectively."))
    row=next(x for x in rows if x[0]=="Challenge 3")
    results["results"].append(
        f"In an exploratory check of the three-body challenge panel, dilation brought {row[2]} distance sets "
        f"into tolerance and took {row[3]} out. Of {row[4]} false energy passes, {row[5]} had a smaller maximum "
        f"distance error and {row[6]} entered tolerance. S1 File gives both directions of change for every panel.")


def thresholds(cfg,values,results):
    import journal_thresholds as alg

    methods=results["methods"]
    methods[1]=methods[1].split("We evaluated every distinct")[0]+(
        "We swept cutoffs downwards with scores equal to the cutoff classified positive. We omitted points "
        "with zero true positives. We replaced the lowest observed cutoff by the rule predicting positive for "
        "everyone, since scores on future data can fall below the observed minimum. An exact tie favored the "
        "highest numeric cutoff, with the constant rule ranked last. The same convention defined the test "
        "curve. Two sweeps of the ordered validation points suffice for Relative.")
    methods[3]=(
        "We estimated class means and variances from training data alone, using the class count as divisor. "
        "Let a and b be negative and positive class means for a feature z, with variances v and w. The floor "
        "d was one millionth of the maximum of v, w and (a − b)². For Linear we pooled first and used "
        "z(b − a)/max(d, (v + w)/2). For Gaussian we first replaced v and w individually by their maximum "
        "with d, then used z²(1/v − 1/w)/2 + z(b/w − a/v). We summed over features, assigning zero when "
        "d was zero and omitting constant intercepts.")
    methods[-1]=(
        "We repeated selection over the other prevalence intervals. Separately, Smoothed used the same "
        "Relative candidates with validation rates (TP + 0.5)/(P + 1) and (FP + 0.5)/(N + 1) for each "
        "nonconstant rule. TP and FP count true and false positives among P positives and N negatives. "
        "The constant rule retained rates of one. We recomputed both validation optima with these rates. "
        "All test comparisons used unadjusted counts.")
    averages=defaultdict(list)
    rows=[]
    for panel in values["panels"]:
        for j,(lo,hi) in enumerate(cfg["ranges"]):
            for scorer in alg.SCORERS:
                splits=[x for x in panel["records"] if x["interval"]==j and x["scorer"]==scorer]
                def retention(r,key,ends=(lo,hi)):
                    return min(alg.normalized(r["selected"][key]["test"],opt,q)
                               for opt,q in zip(r["oracle"],ends,strict=True))
                differences=[retention(r,"Relative")-retention(r,"Midpoint") for r in splits]
                averages[j].append(fmean(differences))
                means=[fmean(retention(r,rule) for r in splits) for rule in ("Relative","Midpoint",alg.SMOOTH)]
                rows.append([panel["name"],scorer,f"{lo:g}-{hi:g}",*map(number,means),number(fmean(differences)),
                             number(min(differences)),number(max(differences))])
    results["tables"][3]=table("Sensitivity to prevalence and smoothing",
        ["Data","Score","Range","Rel.","Mid.","Sm.","Diff.","Min.","Max."],rows,
        "Rel., Mid. and Sm. give mean worst retention for Relative, Midpoint and Smoothed. Diff. is the "
        "paired mean of Relative minus Midpoint. Min. and Max. bound that difference across splits.")
    for j,(lo,hi) in enumerate(cfg["ranges"]):
        results["results"].append(f"Over {lo:g} to {hi:g}, the mean paired difference across equally weighted "
                                  f"panels was {number(fmean(averages[j]))} for Relative minus Midpoint.")


def describe_intervals(results, *, explicit=True):
    """Each call to the estimator uses the sources in one phase as its family."""
    tables=list(results["tables"])
    methods=list(results["methods"])
    follow=results.get("followup")
    ranking=follow and "selection_code_sha256" in follow["settings"]
    target="task" if ranking else "unit"
    indices=[0,len(tables)-2] if follow else [0]
    single=all(len(tables[i]["rows"])==1 for i in indices)
    scope=("Each analysis included one source, so its Bonferroni divisor was one. "
           "Normal intervals are pointwise nominal 95% ranges." if single else
           "Within each analysis, we divided the two-sided 5% error rate by the number of sources "
           "for the normal intervals (Bonferroni).")
    if follow:
        scope+=" We made no simultaneous coverage claim across the initial and additional analyses."
    order="" if ranking else "We subtracted the first mean from the second. "
    methods[1]=(f"{order}The mean differences are fixed by the measurements for the observed {target}s. "
                f"We examined sensitivity to sampling independent {target}s within strata. {scope} "
                f"We withheld a normal interval below 30 {target}s per stratum or at zero standard error. "
                "For each source, 3,000 within-stratum bootstrap draws with seed 14371 gave pointwise "
                "nominal 95% percentile ranges, withheld for constant values. These ranges alone do not "
                "justify inference about a wider population. We also checked row weighting, trimming one "
                f"tenth of each tail rounded down, medians and single-{target} omissions. S1 File gives screening totals.")
    for i in indices:
        n=len(tables[i]["rows"])
        normal=("pointwise" if n==1 else f"adjusted across {n} sources in this table")
        labels=f"A and B count {target}s in the first and second conditions."
        if groups:=results.get("condition_labels"):
            labels=(f"A counts units for {groups[0]} and B for {groups[1]}. "
                    f"Change is {groups[1]} minus {groups[0]}, computed before rounding.")
        if explicit:
            from journal_reporting import interval_note
            ranges=interval_note(n)+f" Both assume independent {target}s."
        else:
            # Issued manuscripts retain the precise wording used during assessment.
            ranges=(f"Normal ({normal}) and Bootstrap (pointwise) are nominal 95% sensitivity ranges assuming "
                    f"independent {target}s, without an inference to a wider population.")
        tables[i]=dict(tables[i],note=f"{labels} Observed mean differences are fixed. {ranges}")
    return dict(results,methods=methods,tables=tables)


def measurement_summary(cfg,results):
    """Use the same units, sample sizes and order as the paired or independent tables."""
    data=cfg["data"]
    left,right=data["groups"]
    paired=cfg["design"]=="paired"
    extra=results.get("followup")
    ranking=extra and "selection_code_sha256" in extra["settings"]
    unit=data["measure"]
    methods=list(results["methods"])
    initial=results["tables"][0]["rows"]
    def describe(row):
        label,n,m,a,b,change,*_=row
        if ranking:
            return (f"On the {label} panel of {n} tasks, mean {data['value']} was {a}% for {left} "
                    f"and {b}% for {right}, a difference of {change} {unit}.")
        size=f"{n} pairs" if paired else f"{n} and {m} units, respectively"
        return (f"In {label}, the means for {left} and {right} were {a} and {b} {unit} "
                f"({size}). The difference was {change} {unit}.")
    abstract=describe(initial[0])
    if results.get("validation"):
        external=next(s for s in results["validation"]["samples"] if s["role"]=="external")
        label=external["sample"]
        abstract=describe(next(row for row in initial if row[0]==label))
        revised="diagnostic" in results
        if revised:
            _,n,_,a,b,diff,*_=next(row for row in initial if row[0]==label)
            abstract=(f"In {label}, mean absolute errors for {left} and {right} were {a} and {b} {unit} "
                      f"across {n} paired units. The difference calculated from unrounded means was {diff} {unit}.")
        params=results["validation"]["parameters"]
        rows={t["title"]:row for t in results["tables"] for row in t["rows"] if row[0]==label}
        if external["reversal"]!="untested":
            _,events,avg,lo,hi,baseline=rows["Large errors after averaging and at fixed settings"]
            abstract+=(f" Among {events} event cases, {avg} had a mean absolute error of at least "
                       f"{params['threshold']} {unit} across {left} settings. At fixed settings, the counts "
                       f"ranged from {lo} to {hi}, compared with {baseline} for {right}.")
        if external["budget"] not in ("unused","untested"):
            _,rival,other,err,_=rows["Strongest alternative within the declared budget"]
            budget=params["budget"]
            basis=f"per {data['unit']}-day" if revised else "per case"
            rule="best prespecified alternative" if revised else "best competing method"
            abstract+=(f" With a limit of {budget['limit']} {budget['unit']} {basis}, mean absolute error "
                       f"was {err} {unit} for {budget['candidate']} and {other} for the {rule} ({rival}).")
        if external["interval"] not in ("unused","untested"):
            _,n,a,b,ea,eb,wa,wb=rows["Coverage and accuracy on common cases"]
            x,y=params["intervals"]["pair"]
            origin="derived" if external["interval_source"]=="derived" else "observed"
            abstract+=(f" Using {origin} summaries on {n} cases, {x} and {y} missed {a} and {b} targets "
                       f"with mean widths of {wa} and {wb} {unit}, respectively.")
            if revised:
                abstract+=f" Their midpoint mean absolute errors were {ea} and {eb} {unit}."
    elif results.get("exhibits") and len(initial)==2:
        abstract+=" "+describe(initial[1])
    elif len(initial)>1:
        abstract+=f" This is the first of {len(initial)} sources."
    updated=dict(results,methods=methods,results=[])
    if extra:
        additional=results["tables"][-2]["rows"]
        if len(additional)==1:
            abstract+=" "+describe(additional[0])
        else:
            abstract+=" "+results["results"][-1]
        follow=list(results["followup_methods"])
        date=extra["local_record"][:10]
        follow[0]=(f"We recorded the follow-up inputs locally on {date} UTC. "
                   f"Our directional prediction was as follows. {extra['design']['hypothesis']}")
        updated["followup_methods"]=follow
    if ranking:
        methods[0]=(f"We compared {left} (A) with {right} (B) using mean {data['value']} as a percentage. "
                    f"We first averaged held-out scores within each task and rule. We report {right} minus "
                    f"{left} in {unit}, giving each complete task pair equal weight. We used the differences "
                    "within tasks for resampling, trimming and the median.")
        follow[2]=("We applied the same rules to the additional panel. We required disjoint task labels "
                   "and calculated the intervals separately for each panel.")
    return dict(updated,abstract=abstract)


def assessment_methods(plan,results):
    """Prepare the assessment text after the draft and its diagnostic inputs have been frozen."""
    if plan["kind"]=="measurements":
        return measurement_summary(plan["config"],results)
    methods=list(results["methods"])
    if plan["kind"]=="linkage":
        # The two fixed additions in linkage() are separate sentences in the manuscript.
        methods[0]=methods[0].replace(".We excluded", ". We excluded")
        methods[2]=methods[2].replace(".Any recorded", ". Any recorded")
        methods.append(
            "We used existing event records for secondary analysis. We used the recorded identifiers "
            "locally to link events, compare eligibility and count repeat observations. The manuscript "
            "and S1 File report counts and summary statistics without visitor or session identifiers. "
            "The underlying logs are not redistributed here.")
    return dict(results,methods=methods)


def linkage(values,results):
    sample=next(x for x in values["samples"] if x["period"]=="Holdout")
    cohorts=values["cohorts"]
    methods=results["methods"]
    methods[0]+=(
        "We excluded rows lacking either identifier from key construction. Within an analysis, all keys first "
        "seen in either entry interval competed together for that ID. The first event on the winning key determined "
        "the cohort. Later keys within the entry period could displace earlier ones. This retrospective selection "
        "can condition the sample on later activity. Before ranking new entrants we excluded IDs seen in the "
        "earlier part of that archive or matching the comparison files.")
    methods[2]+=(
        "Any recorded event on a key reset its inactivity clock, regardless of type. In the separate pooled "
        "analysis we fixed the selected entry time and then used the merged event sequence for the ID from "
        "that time, applying the inactivity cutoff to that sequence.")
    name=sample["name"]
    for t in results["tables"]+results["supplement"]:
        for row in t["rows"]:
            if row[0]==name+" (holdout)":
                row[0]=name+" (entrants)"
    results["tables"][0]["note"]=(
        "Gaps counts selected keys with a qualifying gap. Changed counts keys changing state at either horizon. "
        "Entrants denotes the comparison after excluding earlier IDs. Only the exploratory analysis pools keys. "
        "It shares its sample with the earlier comparison.")
    label="negative" if cohorts["direction"]=="decrease" else "positive"
    component="exposure" if cohorts["dominant"]=="exposure" else "outcome"
    summary=results["abstract"].split("The directional criterion")[0].strip()
    results["abstract"]=(summary.replace("paired range","paired 95% bootstrap range")+
                         f" We evaluated whether the point estimate was {label} and whether the {component} component "
                         "accounted for more than half the change in that direction.")
    rows=results["tables"][3]["rows"]
    for row in rows:
        rule,group=row[:2]
        # Use counts from the original joint cells, even when a group proportion is undefined.
        j={"Continued":1,"Limited":3}[rule]
        subset=[c for c in sample["pairs"] if "AB"[c[0]]==group]
        m=[sum(c[-1] for c in subset if c[k]==4) for k in (j,j+1)]
        require(subset and all(c[j]!=4 or c[j+1]==4 for c in subset),
                "Nonmonotone threshold movers in the paired states")
        for h in (0,1):
            full,pre=row[3+h],row[5+h]
            if "NA" not in (full,pre):
                require(int(full.split("/")[1])-int(pre.split("/")[1])==m[h],
                        "Mover counts disagree with group denominators")
        row.extend(map(str,m))
    results["tables"][3]["columns"]=["Rule","Group","Late","Full 1","Full 2","Pre 1","Pre 2","M1","M2"]
    results["tables"][3]["note"]+=(
        " M1 and M2 count movers at the shorter and longer horizons. Once a mover, a key stays one "
        "under that rule. Their difference M2 minus M1 thus counts all new movers.")
    majority=results["tables"][1]["rows"]
    summary=next(r for r in majority if r[0]==name+" (entrants)")
    contrast=next(r for r in results["tables"][0]["rows"] if r[0]==name+" (entrants)")
    if contrast[-2]!="NA" and summary[1]!="NA":
        results["abstract"]+=f" The exposure and outcome contributions were {summary[1]} and {summary[2]} points, respectively."


def complete(reg,source,results,choice,context=None):
    plan=reg["plan"]
    kind=plan["kind"]
    values=source["values"]
    revised={**results,"diagnostic":choice}
    for key in ("methods","results","tables","supplement"):
        revised[key]=list(results[key])
    if kind=="linkage":
        from copy import deepcopy
        revised=deepcopy(revised)
        linkage(values,revised)
    elif kind in ("thresholds","oscillators"):
        (thresholds if kind=="thresholds" else oscillators)(plan["config"],values,revised)
    if context:
        revised["supplement"].append(context)
        revised["methods"].append("S1 File documents how each input was obtained and mapped to the analysis fields.")
    extra=diagnostic.evaluate(plan,values,choice)
    revised["tables"].append(extra)
    if results.get("exhibits"):
        revised["condition_labels"]=plan["config"]["data"]["groups"]
        revised=describe_intervals(revised,explicit=reg.get("interval_scope")=="explicit_levels")
    if results.get("validation"):
        revised=measurement_summary(plan["config"],revised)
    return revised


def technical_appendix(reg,source,results):
    """Specify the numerical conventions used by the programs and make results checkable row by row."""
    kind=reg["plan"]["kind"]
    cfg=reg["plan"]["config"]
    if results.get("validation"):
        for i,summary in enumerate(results["supplement"]):
            if summary["title"]=="Screening":
                results["supplement"][i]=dict(summary,note=(
                    "Prepared measurement rows after initial eligibility filtering. Excluded counts units "
                    "lost at this stage only. See Validation sample coverage for the original and retained units."))
    if results.get("validation") and results.get("exploratory"):
        import journal_verify
        verified=journal_verify.omission_checks(results["validation"],results["supplement"])
        if verified:
            results["checks"].append(
                "For each sample and count column, summing the reductions over disjoint group omissions "
                "reproduced the full count. Recomputing the strict margins reproduced the summary rows. "
                "Rows below give sample, group, omission count, strict persistence count, minimum and maximum margin. "
                +str(verified))
            results["methods"].append(
                "For disjoint omissions we checked that the reductions in each count summed to the full count. "
                "We recomputed the minimum and maximum margins from the individual omission rows.")
    if kind=="measurements" and cfg["design"]=="paired":
        results["methods"].append(
            "For each source we used one stratum of complete units. The standard error was the sample "
            "standard deviation of the paired differences divided by the square root of the number of "
            "pairs. The normal and bootstrap intervals are nominal sensitivity summaries. Dependence "
            "between units can invalidate their coverage.")
        results["tables"][0]["note"]+=" The intervals assume independent units and the bootstrap resamples entire pairs."
        if results.get("exhibits"):
            count=len(results["tables"][0]["rows"])
            results["methods"][-1]+=(f" For the {count} primary comparisons each normal interval used "
                                    f"{100-5/count:g}% nominal marginal coverage for a 95% family level.")
    if kind=="oscillators":
        import journal_oscillators as osc
        exact=[]
        for i,system in enumerate(cfg["systems"],1):
            e,r=osc.reference(system["masses"],system["springs"])
            exact.append([i,repr(e),", ".join(map(repr,r))])
        results["supplement"].append(table("Analytic references",
            ["System","E","Root mean square distances"],exact,
            "Pair order follows Table 1. The observations list contains the retained rank, energy and "
            "lengths at both nominal sizes. Within each calculation read the energy first, the lengths "
            "next and the retained rank last. System and window indices in observations start at zero."))
        results["methods"].insert(3,
            "We normalized each two-body Gaussian before overlap truncation. In three-body inverse "
            "iteration, S and H denote the overlap and Hamiltonian matrices. We initialized with the "
            "previous coefficient vector extended by zero, or the first unit vector on the first step. "
            "We solved with H minus the shift times S against S times the current vector and normalized "
            "in the S metric. We reused the last shift when the shifted matrix remained positive definite. "
            "Otherwise we started below the candidate energy by one tenth of its absolute value, doubling "
            "the offset until Cholesky factorization succeeded. Every eighth iteration we tried a new "
            "offset of one tenth of the current energy minus shift gap. After 40 iterations we also tried "
            "half the gap if that failed. We stopped as soon as the decrease in energy was at most 1e-13 "
            "times the current absolute energy. Failure to stop in 200 iterations aborted the calculation.")
        results["methods"].append(
            "S1 File reports the individual early and late energies, retained ranks and distances, with "
            "analytic reference values and condition identifiers for reconstructing each classification.")
    elif kind=="thresholds":
        import journal_thresholds as alg
        results["methods"][0]="We assumed 0 < p < 1 throughout a closed prevalence interval. "+results["methods"][0]
        records=[]
        for ds in source["values"]["panels"]:
            for rule in alg.SCORERS:
                splits=defaultdict(list)
                for r in ds["records"]:
                    if r["scorer"]!=rule:
                        continue
                    limits=cfg["ranges"][r["interval"]]
                    def retention(name,raw=r,qs=limits):
                        return min(alg.normalized(raw["selected"][name]["test"],c,q)
                                   for c,q in zip(raw["oracle"],qs,strict=True))
                    splits[r["split"]].append(number(retention("Relative")-retention("Midpoint"),8))
                for label,deltas in splits.items():
                    records.append([ds["name"],rule,label,*deltas])
        results["supplement"].append(table("Matched differences by split",
            ["Data","Score","Split",*[" to ".join(map(str,r)) for r in cfg["ranges"]]],records,
            "Relative minus Midpoint using unsmoothed test counts. No independent sampling across intervals."))
        results["methods"].append(
            "S1 File records every selected cutoff and the confusion counts for validation and testing. "
            "Each vector gives true positives, false positives, total positives and total negatives, in order. "
            "A null cutoff means that everyone is classified positive. For each split, validation and oracle "
            "give the unsmoothed endpoint optima on validation and test data, respectively. A cutoff selected "
            "on validation can coincide with an extreme test score. Its test classification still follows "
            "the inclusive threshold, even when the test sweep represents all positive by a constant rule.")
    elif kind=="linkage":
        methods=results["methods"]
        methods[4]=methods[4].replace("The external prediction required","The earlier directional criterion required")
        methods.append(
            "To reconstruct E at each horizon, take high exposure under Full from G and outcome status from U. "
            "For O take high exposure from U and outcome status from G. If both events remain, their order "
            "is the order under U. A mover in the hybrid therefore requires state 4 under U with both events "
            "retained. S1 File gives the state codes, input definitions and exclusion rules by sample.")
        methods.append(
            "We reset Python random.Random to 14371 for each resampled contrast. Within each draw, we "
            "processed A then B, sorting the four-state tuples lexicographically within each cohort. We "
            "used binomialvariate on the remaining draw size with probability equal to the cell count "
            "divided by the original count still unallocated. We stopped at zero remaining draws and "
            "assigned the remainder to the final cell. For each percentile p we used zero-based index "
            "round(p times (n minus 1)) among n sorted, defined draws, rounding half to even.")
        g=results["tables"][0]
        g["columns"][2]="Units"
        g["note"]=("A unit is the selected key except in the pooled exploratory analysis, where it is the "
                   "merged ID sequence. Gaps and Changed count units with a qualifying gap or a state change "
                   "at either horizon, respectively. The pooled and earlier analyses share the same IDs.")
        proportions=[]
        for name,_,units,gaps,changed,*_ in g["rows"]:
            proportions.append([name,number(100*int(gaps)/int(units),4),number(100*int(changed)/int(units),4)])
        results["supplement"].append(table("Gap incidence and changed classifications",
            ["Sample","Gap percent","Changed percent"],proportions,
            "Both percentages use all selected units for that sample as denominator."))
        if results["diagnostic"]=="leverage":
            name=next(x["name"] for x in source["values"]["samples"] if x["period"]=="Holdout")
            results["tables"][-1]["title"]=name+" entrant cells reversing the sign after one omission"
    return results
