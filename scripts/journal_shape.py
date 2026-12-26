"""Out-of-panel check for an irreducible relative error under uniform length rescaling."""
import math
from itertools import permutations, product

from journal_values import require, positive, number, table
import journal_oscillators as osc


def canonical(s):
    values=[]
    for order in permutations(range(3)):
        m=tuple(s["masses"][i] for i in order)
        k=tuple(s["springs"][osc.three.PAIRS.index(tuple(sorted((order[i],order[j]))))] for i,j in osc.three.PAIRS)
        values.append((m,k))
    return min(values)


def validate(cfg,reg,source,root):
    base=reg["plan"]["config"]
    require(set(cfg)=={"systems","seeds","windows"} and 1<=len(cfg["systems"])<=30 and
            1<=len(cfg["seeds"])<=25 and 1<=len(cfg["windows"])<=30,"Use a finite three-body panel")
    require(all(type(x) is int and 0<x<2**32 for x in cfg["seeds"])
            and len(set(cfg["seeds"]))==len(cfg["seeds"]) and set(cfg["seeds"]).isdisjoint(base["seeds"]),
            "Use distinct new seeds")
    require(all(positive(a) and positive(b) and a<b for a,b in cfg["windows"])
            and len(set(map(tuple,cfg["windows"])))==len(cfg["windows"]),"Check the new width ranges")
    used={canonical(x) for x in base["systems"] if len(x["masses"])==3}
    for system in cfg["systems"]:
        require(set(system)=={"masses","springs"} and len(system["masses"])==len(system["springs"])==3 and
                all(positive(x) for x in system["masses"]+system["springs"]),"Invalid oscillator")
        key=canonical(system)
        require(key not in used,"Reused Hamiltonian, possibly relabeled")
        used.add(key)
        osc.reference(system["masses"],system["springs"])
    return {}


def settings(cfg):
    return cfg


def measure(cfg,reg,source,root):
    base=reg["plan"]["config"]
    rows=[]
    for i,j,seed in product(range(len(cfg["systems"])),range(len(cfg["windows"])),cfg["seeds"]):
        pair=[osc.solve(cfg["systems"][i],["followup",*cfg["windows"][j]],seed,size,base["trials"])
              for size in base["sizes"]]
        rows.append([i,j,seed,*pair])
    return rows


def shape_error(ratios,tau):
    lo,hi=min(ratios),max(ratios)
    lower,upper=(1-tau)/lo,(1+tau)/hi
    error=(hi-lo)/(hi+lo)
    factor=2/(hi+lo)
    require(math.isclose(error,max(abs(factor*x-1) for x in ratios),abs_tol=1e-12) and
            ((lower>upper)==(error>tau) or abs(error-tau)<1e-14),"Inconsistent common scale limits")
    return error


def analyze(cfg,reg,source,values):
    base=reg["plan"]["config"]
    tau=base["tolerance"]
    counts=[[0]*7 for s in cfg["systems"]]
    expected=set(product(range(len(counts)),range(len(cfg["windows"])),cfg["seeds"]))
    systems=[]
    for i,s in enumerate(cfg["systems"],1):
        _,r=osc.reference(s["masses"],s["springs"])
        systems.append([i, *[", ".join(map(str,v)) for v in (s["masses"],s["springs"],r)]])
    for i,j,t,early,late in values:
        require((i,j,t) in expected,"Missing or duplicate comparison")
        expected.remove((i,j,t))
        system=cfg["systems"][i]
        x=osc.score(system,early,late)
        exact=osc.reference(system["masses"],system["springs"])[1]
        residual=shape_error([v/w for v,w in zip(late[1:-1],exact,strict=True)],tau)
        passed=x["rank_up"] and x["step"]<=tau and x["virial"]<=tau
        false=passed and x["radius"]>tau
        failed=false and residual>tau
        guarded=false and x["motion"]<=tau
        flags=(True,passed,false,failed,guarded,guarded and failed,residual if false else 0)
        for h,status in enumerate(flags):
            if h<6:
                counts[i][h]+=int(status)
            else:
                counts[i][h]=max(counts[i][h],status)
    require(not expected,"Incomplete follow-up")
    totals=[sum(x) for x in zip(*[r[:6] for r in counts],strict=True)]
    n,p,f,bad,left,still=totals
    rows=[[i,*r[:6],number(r[-1],6) if r[2] else "NA"] for i,r in enumerate(counts,1)]
    decision="met" if bad else "missed" if f else "unevaluable"
    return dict(public=values,abstract=f"Among {f} false passes after the virial check on {len(counts)} new "
                f"systems, no common dilation could restore accuracy in {bad} cases." if f else
                "The new panel had no false passes after the virial check.",
                methods=[
                    f"The added panel used {len(counts)} three-body Hamiltonians, {len(cfg['windows'])} width "
                    f"windows per Hamiltonian and {len(cfg['seeds'])} new seeds per window. The solver, basis "
                    "sizes and screens were unchanged. No Hamiltonian repeated an earlier one under relabeling. "
                    "S1 File lists the settings and paired measurements.",
                    "For each pair divide its computed root mean square distance by its exact value. Let L and "
                    "H denote the smallest and largest ratios. After applying a positive common factor s, the "
                    "largest absolute relative error is the maximum of 1 − sL and sH − 1. These two linear "
                    "functions meet at the minimum, where s = 2/(H + L) and the error is (H − L)/(H + L). "
                    "We checked this minimum against the intersection of the three intervals of acceptable "
                    "scale factors. This reference-based diagnostic describes shape distortion. It cannot be "
                    "used as a stopping test when the exact distances are unknown."],
                tables=[table("Common scaling limits in the additional three-body panel",
                              ["Case","Pairs","Pass","False","Shape","Left","Both","Max."],rows,
                              "Pass requires rank growth, energy stability and virial balance. Shape counts "
                              "false passes with no acceptable common scale factor. Left counts false passes "
                              "surviving the distance screen. Both is their intersection. Max. is the greatest "
                              "minimized error among false passes, or NA when there were none.")],
                results=[f"Of {n} additional comparisons, {p} passed the energy and virial screens together. "
                         f"The distance screen left {left} false passes, of which {still} could not be corrected "
                         "by any common rescaling."],
                supplement=[table("Additional oscillator systems",["Case","Masses","Coefficients","Exact lengths"],
                                  systems,"Additional measurements use the same row format as the original observations. "
                                  "All indices here start at one. Follow-up observation indices start at zero.")],
                checks=[f"The scale intersection and minimum-error tests agreed. Prediction {decision}."],
                audit=[f"추가 물리계 {len(counts)}개 · 비교 {n}쌍 · 두 검사 오통과 {f}건 중 공통 배율로 교정 불가 {bad}건"])
