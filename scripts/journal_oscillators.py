"""Finite Gaussian-basis diagnostic benchmark against oscillator normal modes."""
from math import fsum, isclose, sqrt
from itertools import product

import _two_body as two
import _three_body as three
from journal_values import number, positive, ratio, require, table


def energy(m, k):
    """Sum of the two positive internal frequencies from trace and product."""
    if len(m) == 2:
        return 1.5 * sqrt(2*k[0]*(1/m[0]+1/m[1]))
    trace = 2*fsum(v*(1/m[a]+1/m[b]) for v,(a,b) in zip(k,three.PAIRS,strict=True))
    det_g = fsum(1/(m[a]*m[b]) for a,b in three.PAIRS)
    det_k = fsum(k[a]*k[b] for a,b in three.PAIRS)
    return 1.5*sqrt(trace+4*sqrt(det_g*det_k))


def reference(m,k):
    """Evaluate the same ground state in mass-weighted Jacobi coordinates."""
    a,b = m[:2]
    p = 1/a + 1/b
    omega = sqrt(2*k[0]*p)
    exact, lengths = 1.5*omega, [sqrt(1.5*p/omega)]
    if len(m) == 3:
        u = sqrt(p)
        v = sqrt(1/(a+b)+1/m[2])
        vectors = [(u,0), (u*b/(a+b),v), (-u*a/(a+b),v)]
        # D is twice the potential matrix. sqrt(D) = (D + sqrt(det D) I) / tr(sqrt(D)).
        xx,xy,yy = (2*fsum(t*w[i]*w[j] for t,w in zip(k,vectors,strict=True))
                    for i,j in ((0,0),(0,1),(1,1)))
        root = sqrt(xx*yy-xy**2)
        trace = sqrt(xx+yy+2*root)
        exact = 1.5*trace
        lengths = [sqrt(1.5*((yy+root)*x*x-2*xy*x*y+(xx+root)*y*y)/(root*trace)) for x,y in vectors]
    require(isclose(exact,energy(m,k),rel_tol=1e-11), "Inconsistent ground energies")
    for i,r in enumerate(lengths):
        h = k[i]*1e-4
        def at(delta, index=i):
            return energy(m,[x+delta if j == index else x for j,x in enumerate(k)])
        numerical = (at(h)-at(-h))/(2*h)
        require(isclose(numerical,r*r,rel_tol=2e-7), "Pair distance failed the energy derivative check")
    return exact,lengths


def validate(plan):
    require(set(plan) == {"systems","windows","seeds","trials","sizes","tolerance"},
            "Specify systems, windows, seeds, trials, sizes and tolerance")
    systems = plan["systems"]
    require(2 <= len(systems) <= 30 and {len(s["masses"]) for s in systems} == {2,3},
            "Include both two- and three-body ground states")
    for s in systems:
        m,k = s["masses"],s["springs"]
        require(set(s)=={"masses","springs"} and len(k)==(1 if len(m)==2 else 3)
                and all(positive(v) for v in m+k), "Use positive masses and spring coefficients")
        reference(m,k)
    require(len({(tuple(s["masses"]),tuple(s["springs"])) for s in systems})==len(systems),
            "Duplicate oscillator")
    require(positive(plan["tolerance"]) and plan["tolerance"] < .1 and
            type(plan["trials"]) is int and 1<=plan["trials"]<=200, "Check tolerance and candidates")
    a,b=plan["sizes"]
    require(type(a) is type(b) is int and 3 <= a < b <= 60, "Use increasing basis sizes")
    seeds=plan["seeds"]
    require(1 <= len(seeds) <= 25 and all(type(s) is int and 0<s<2**32 for s in seeds)
            and len(set(seeds))==len(seeds), "Use distinct positive seeds")
    windows=plan["windows"]
    require(2 <= len(windows) <= 40 and {"primary","challenge"} == {r[0] for r in windows}
            and all(len(r)==3 and positive(r[1]) and positive(r[2]) and r[1]<r[2] for r in windows)
            and len(set(tuple(r[1:]) for r in windows))==len(windows), "Use separate width windows")


def solve(system, window, seed, n, trials):
    masses,k = system["masses"], system["springs"]
    def terms(v):
        return dict(inverse=0,linear=0,square=v)
    lo,hi = window[1:]
    if len(masses)==2:
        problem = dict(mu=1/(1/masses[0]+1/masses[1]),level=0,**terms(k[0]))
        result = two.solve(problem,lo,hi,n)
        return [result["energy"], result["rms_radius"], result["kept"]]
    problem = dict(masses=masses,potentials={p:terms(x) for p,x in zip(three.PAIR_NAMES,k,strict=True)})
    result = three.solve(problem,lo,hi,n,seed=seed,trials=trials)
    return [result["energy"],*[result[name] for name in three.DISTANCES],result["size"]]


def measure(plan):
    validate(plan)
    rows = []
    for i,s in enumerate(plan["systems"]):
        seeds = [0] if len(s["masses"]) == 2 else plan["seeds"]
        for j,seed in product(range(len(plan["windows"])), seeds):
            entries = [solve(s,plan["windows"][j],seed,n,plan["trials"]) for n in plan["sizes"]]
            rows.append([i,j,seed,*entries])
    return dict(rows=rows)


def distance(x, y):
    return max(abs(a/b-1) for a,b in zip(x,y,strict=True))


def score(s, early, late):
    target, exact = reference(s["masses"],s["springs"])
    e, *r, rank = late
    require(all(positive(x) for x in early+late) and len(r)==len(exact), "Invalid oscillator dimensions")
    v = fsum(k*x*x for k,x in zip(s["springs"],r,strict=True))
    require(e>v>0, "Nonpositive kinetic or potential energy")
    corrected = 2*sqrt((e-v)*v)
    require(corrected >= target*(1-1e-8) and e >= corrected*(1-1e-12),
            "Variational ordering failed. Inspect numerical stability.")
    factor = ((e-v)/v)**.25
    return dict(energy=e/target-1, radius=distance(r,exact), step=abs(early[0]/e-1),
                motion=distance(early[1:-1], r), virial=abs(1-2*v/e),
                scaled_energy=corrected/target-1, scaled=distance([x*factor for x in r],exact),
                rank_up=rank>early[-1])


def counts(rows, tol):
    def flags(x):
        step = x["step"] <= tol and x["rank_up"]
        v = x["virial"] <= tol
        spatial = x["motion"] <= tol
        return step, step and v, step and spatial, step and v and spatial

    panels = []
    for j, title in enumerate(("Energy","Energy + virial","Energy + lengths","All three")):
        kept = [x for x in rows if flags(x)[j]]
        accepted = sum(x["radius"]<=tol for x in kept)
        panels.append(dict(rule=title, n=len(rows), pass_n=len(kept), errors=len(kept)-accepted,
                           good=accepted, abstain=len(rows)-len(kept),
                           rejected_good=sum(x["radius"]<=tol for x in rows)-accepted,
                           worst=max((x["radius"] for x in kept),default=None)))
    return panels


def witness(t):
    # Pair 12 is the first normal mode for masses 1, 1, 2 with equal internal frequencies.
    r = 1+sqrt(t)
    return dict(r=r,energy=(r+1/r)/2-1,pair=1-1/sqrt(r))


def analyze(plan, records):
    validate(plan)
    tau = plan["tolerance"]
    groups = [(p,n) for p in ("primary","challenge") for n in (2,3)]
    buckets = {g:[] for g in groups}
    expected = {(i,j,h) for i,s in enumerate(plan["systems"]) for j in range(len(plan["windows"]))
                for h in ([0] if len(s["masses"]) == 2 else plan["seeds"])}
    for i,j,seed,early,late in records["rows"]:
        require((i,j,seed) in expected,"Repeated or unknown oscillator condition")
        expected.remove((i,j,seed))
        s = plan["systems"][i]
        window = plan["windows"][j]
        row = score(s, early, late)
        row.update(system=i+1, window=j+1, seed=seed)
        buckets[window[0],len(s["masses"])].append(row)
    require(not expected,"Incomplete basis sweep")
    details, guard, scaled, sensitivity = [],[],[],[]
    panels = {}
    for key,cases in buckets.items():
        label = f"{key[0].capitalize()} {key[1]}"
        panels[key] = counts(cases,tau)
        for p in panels[key]:
            guard.append([label,p["rule"],p["pass_n"],p["errors"],p["rejected_good"],number(p["worst"],5)])
        improved = sum(x["scaled"] < x["radius"]-1e-12 for x in cases)
        worse = sum(x["scaled"] > x["radius"]+1e-12 for x in cases)
        scaled.append([label,len(cases),sum(x["energy"]<=tau for x in cases),
                       sum(x["radius"]<=tau for x in cases),improved,worse,
                       sum(x["scaled"]<=tau for x in cases)])
        for mult in (.1,1,10):
            a,b,_,d = counts(cases,tau*mult)
            sensitivity.append([label,number(tau*mult,5), *[ratio(z["errors"],z["pass_n"]) for z in (a,b,d)]])
        for x in cases:
            details.append([label,x["system"],x["window"],x["seed"],
                            *[number(x[k],8) for k in ("energy","radius","step","motion","virial","scaled_energy","scaled")]])
    c = witness(tau)
    a,b,_,d = panels["challenge",3]
    def outcome(p):
        return f"{p['errors']} errors among {p['pass_n']} passes" if p["pass_n"] else "no passes"
    example = (f"For a calculated counterexample, take masses 1, 1 and 2, with coefficients 0.125, 0.25 and "
               f"0.25 for pairs 12, 13 and 23. Both internal angular frequencies are unity. In mass-weighted "
               f"Jacobi coordinates use a product of normalized isotropic Gaussians with inverse squared "
               f"lengths q and 1/q. The first coordinate describes pair 12. Their combined kinetic and "
               f"potential expectations are equal for every positive q. The ratio of trial to exact energy "
               f"is (q + 1/q)/2, but the ratio of trial to exact root mean square separation for pair 12 is "
               f"1/sqrt(q). At q = 1 + sqrt({tau:g}), the relative energy excess is {number(c['energy'],7)} "
               f"and the relative distance deficit is {number(c['pair'],7)}. The virial residual is zero. "
               "This construction addresses the virial check alone. It is separate from the sampled bases.")
    lo,hi = plan["sizes"]
    methods = [
        "We studied internal ground states in three dimensions with the reduced Planck constant set to unity. "
        "The potential is the sum over pairs of a positive coefficient times squared separation. "
        "All coordinates are relative. We used finite masses and the lowest spatial state. No spin "
        "or binding threshold was inferred. Table 1 specifies the systems. S1 File lists all width windows, "
        "random seeds, numerical measurements and analysis settings.",
        f"We compared nominal basis sizes {lo} and {hi}. For two particles the radial functions were "
        "exp(−r²/b²) on a geometric sequence of b including both endpoints. We projected out overlap "
        "eigenvectors with eigenvalue at most 1e-10 times the largest before solving the symmetric eigenproblem. "
        f"For three particles we used products of these Gaussians over the three pairs. At each addition "
        f"we drew {plan['trials']} candidate triples independently and uniformly in log width within the same "
        "window. We symmetrized over label permutations preserving the masses and couplings, discarded "
        "ill-conditioned additions and selected by energy. Both sizes restarted from the same seed. "
        "The three-body growth is nested, whereas the two-body width grid changes with size.",
        "For the reference calculation we removed the center of mass. For two bodies the squared "
        "frequency is twice the spring coefficient divided by the reduced mass. For three bodies let "
        "x and y be the relative positions of particles one and two with respect to particle three. "
        "The inverse mass matrix G has diagonal entries 1/m(i) + 1/m(3) and off-diagonal entry 1/m(3). "
        "In the potential matrix K each diagonal is the sum of the pair coefficients incident to the "
        "corresponding particle and the off-diagonal is the negative of the coefficient for pair 12. "
        "The squared frequencies are the two eigenvalues of 2GK. The energy is three halves of the "
        "sum of frequencies. We separately computed the ground-state covariance in orthonormal "
        "mass-weighted Jacobi coordinates using the inverse square root of the potential Hessian, "
        "multiplied by three halves for the three spatial axes. We checked each squared distance "
        "against the centered derivative of the energy with respect to its coefficient using a relative "
        "step of 0.0001 and a relative agreement tolerance of 0.0000002.",
        f"A pass required increasing effective rank and a relative energy change no larger than {tau:g}. "
        "Additional screens required the maximum relative change across root mean square distances, "
        "the absolute virial residual |1 − 2V/E|, or both, to meet the same threshold. V is the sum of "
        "each spring coefficient times the corresponding mean squared distance. E is the variational energy. "
        "We normalized changes by the later calculation. A false pass occurs when any later distance "
        "differs from its exact value by more than the relative tolerance. No exact distance enters a rule.",
        "We also tested uniform dilation of the computed state without refitting. With kinetic expectation "
        "T = E − V, changing every length by a factor s gives energy T/s² + Vs². The minimum occurs at "
        "s = (T/V)^(1/4) and equals 2 sqrt(TV). The correction multiplies every distance by s. "
        "We checked that this energy lay between the analytic ground energy and the original expectation "
        "within relative numerical tolerances of 1e-8 and 1e-12 respectively.",
        "The second set of width windows was declared separately before the sweep. It changes the basis "
        "ranges on the same Hamiltonians. We report finite counts with equal weight per condition within "
        "each panel. Seeds, windows and the two basis sizes are related calculations. They do not provide "
        "independent observations from a population of Hamiltonians."]
    settings = table("Oscillator systems in calculation order",
                     ["System","Masses","Pair coefficients","Exact energy"],
                     [[i+1,", ".join(map(str,s["masses"])),", ".join(map(str,s["springs"])),
                       number(reference(s["masses"],s["springs"])[0],6)] for i,s in enumerate(plan["systems"])],
                     "For three bodies the pair order is 12, 13 and 23. The potential contains no extra factor of one half.")
    screening = table("Diagnostic coverage and errors",["Panel","Rule","Pass","False","Lost","Worst"],
                      guard,"Panel numbers give particle counts. False counts inaccurate passes. Lost counts "
                      "accurate cases rejected by the rule. Worst is the largest relative distance error among passes.")
    correction = table("Energy accuracy and the effect of uniform dilation on distances",
                       ["Panel","Total","E","R","Better","Worse","After"],scaled,
                       "E and R count accurate energies and sets of distances before dilation. Better and Worse "
                       "count changes in maximum relative distance error beyond 1e-12. After counts accurate sets after dilation.")
    return dict(abstract=f"Across {len(details)} calculations paired by basis size, the three-body challenge "
                f"panel had {outcome(a)} for the energy rule and {outcome(b)} after the virial check.",
                methods=methods, tables=[settings,screening,correction],
                results=[example, f"In the three-body challenge set all screens together gave {outcome(d)}. "
                         f"S1 File shows sensitivity at one tenth and ten times the primary tolerance."],
                supplement=[table("Tolerance sensitivity",["Panel","Tolerance","Energy","With virial","All"],
                                  sensitivity,"Cells give errors per pass. NA indicates no passes."),
                            table("Condition-level diagnostics",["Panel","System","Window","Seed","Energy error",
                                  "Distance error","Energy step","Distance step","Virial","Scaled energy error",
                                  "Scaled distance error"],details,"Seed zero denotes the deterministic two-body grid.")],
                checks=["Normal-mode energies, energy derivatives and the ordering under dilation were checked.",
                        "The finite panels do not support a population error probability."],
                audit=[f"입력한 진동계 {len(plan['systems'])}개 · 기저 크기별 비교 {len(details)}건",
                       f"3체 추가 범위의 에너지 판정 오통과 {ratio(a['errors'],a['pass_n'])} · 비리얼 추가 {ratio(b['errors'],b['pass_n'])}"])
