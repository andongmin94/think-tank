"""Contrast convergence indicators at fixed coverage using exact pair-size references."""
from collections import defaultdict
from itertools import product
import math
from math import sqrt

from journal_compare import matched
from journal_values import require, table, number
from journal_verify import oscillator_reference


def exact(a,r,m):
    """The radial wavefunction (1+sqrt(a)*x) exp(-a*x^2/2) is positive and has energy 5a."""
    k = r*a*a
    mu = 2*m/(m+2)
    omega = sqrt(4*k/mu)
    def integral(n):
        return math.gamma((n+1)/2)/(2*a**((n+1)/2))
    def moment(n):
        return integral(n)+2*sqrt(a)*integral(n+1)+a*integral(n+2)
    x2 = moment(4)/moment(2)
    y2 = 1.5/(mu*omega)
    c = 2*sqrt(a)*moment(1)/moment(2)
    # Check the radial kinetic integral independently by the squared derivative.
    p = (sqrt(a),-a,-a*sqrt(a))
    kinetic = math.fsum(v*w*integral(2+i+j) for i,v in enumerate(p) for j,w in enumerate(p))/moment(2)
    require(math.isclose(kinetic+a*a*x2+c,5*a,rel_tol=1e-12)
            and math.isclose(kinetic+c/2,a*a*x2,rel_tol=1e-12), "Radial energy or dilation identity failed")
    return 5*a+1.5*omega,[sqrt(x2),sqrt(y2+x2/4),sqrt(y2+x2/4)]


def evaluate(system, early, late, residual, ref, mode=None):
    q = [v/t for v,t in zip(late[1:-1],ref,strict=True)]
    step = abs(early[0]/late[0]-1) if late[-1] > early[-1] else math.inf
    motion = max(abs(x/y-1) for x,y in zip(early[1:-1],late[1:-1],strict=True))
    return dict(system=system,energy=step,overall=max(step,abs(residual)),motion=max(step,motion),
                modes=max(step,mode) if mode is not None else None,error=max(abs(x-1) for x in q),
                shape=(max(q)-min(q))/(max(q)+min(q)))


def harmonic(s):
    panels = defaultdict(list)
    for config,items,label in [(s["config"],s["observations"]["rows"],None),
                               (s["followup"]["settings"],s["followup"]["observations"],"Additional")]:
        for i,j,_seed,early,late in items:
            model = config["systems"][i]
            particles = len(model["masses"])
            if particles != 3:
                continue
            title = label or config["windows"][j][0].capitalize()
            v = sum(k*r*r for k,r in zip(model["springs"],late[1:-1],strict=True))
            panels[title].append(evaluate(i,early,late,1-2*v/late[0],oscillator_reference(model)))
    return panels


def coupled(cfg,rows):
    systems = list(product(cfg["a"],cfg["couplings"],cfg["masses"]))
    expected = set(product(range(len(systems)),range(len(cfg["windows"])),cfg["seeds"]))
    panels = [[] for _ in cfg["sizes"][1:]]
    for i,j,seed,*steps in rows:
        require((i,j,seed) in expected and len(steps)==len(cfg["sizes"]), "Repeated condition or size mismatch")
        expected.remove((i,j,seed))
        a,r,m = systems[i]
        target,ref = exact(a,r,m)
        k = a*a*r
        for n,row in zip(cfg["sizes"],steps,strict=True):
            e,x,y,z,rank,c,ty,noise = row
            require(e>=target*(1-1e-8) and 0 < rank <= n and min(x,y,z,c,ty)>0
                    and math.isclose(y,z,rel_tol=1e-8) and 0<=noise<min(cfg["tolerances"])/10,
                    "Check symmetry, variational bound or numerical noise")
        for idx,(early,late) in enumerate(zip(steps[:-1],steps[1:],strict=True)):
            e,x,y,z,rank,c,ty,_ = late
            vx,vy = a*a*x*x,k*(y*y+z*z-x*x/2)
            tx = e-vx-vy-ty-c
            require(tx > 0 and vy > 0 and early[0] >= e*(1-1e-8), "Invalid kinetic or potential partition")
            rx,ry = (tx-vx+c/2)/e,(ty-vy)/e
            require(abs(rx+ry-(1-2*(vx+vy)/e-c/(2*e)))<1e-10, "Dilation decomposition failed")
            panels[idx].append(evaluate(i,early[:5],late[:5],rx+ry,ref,max(abs(rx),abs(ry))))
    require(not expected, "Missing conditions")
    return systems,panels


def scores(rows, rule, tol, *, strata=None):
    keys = ["energy","overall","motion"] + (["modes"] if rule=="modes" else [])
    chosen = matched(rows,rule,keys,tol,strata=strata)
    bad = {j for j,v in enumerate(rows) if v["error"]>tol}
    shape = {j for j,v in enumerate(rows) if v["shape"]>tol}
    target = chosen[rule]
    return dict(n=len(rows),accurate=len(rows)-len(bad),kept=len(target),false=len(bad & target),
                shape=len(target & shape),lost=len(rows)-len(bad|target),
                misses={key:len(group & bad) for key,group in chosen.items()},
                common=len(target & chosen["overall"]),common_bad=len(target & chosen["overall"] & bad),
                outside=len(target-chosen["overall"]),out_bad=len((target-chosen["overall"]) & bad),
                replaced_bad=len((chosen["overall"]-target) & bad))


def report(cfg,s,obs):
    tau = s["config"]["tolerance"]
    harm,match,swaps,detail = [],[],[],[]
    for title,panel in harmonic(s).items():
        q = scores(panel,"overall",tau)
        harm.append([title,len(panel),q["kept"],q["misses"]["energy"],q["false"],q["shape"],q["lost"]])
    systems,panels = coupled(cfg,obs["rows"])
    primary = None
    for idx,panel in enumerate(panels):
        label = str(cfg["sizes"][idx])+" to "+str(cfg["sizes"][idx+1])
        for t in cfg["tolerances"]:
            q = scores(panel,"modes",t)
            within = scores(panel,"modes",t,strata="system")
            if primary is None:
                primary = q
            match.append([label,t,q["kept"],q["misses"]["energy"],q["misses"]["overall"],
                          q["false"],q["misses"]["motion"],q["lost"]])
            swaps.append([label,t,q["outside"],q["replaced_bad"],q["out_bad"],q["shape"],
                          within["misses"]["energy"],within["misses"]["overall"],within["false"]])
            for i,params in enumerate(systems):
                local = scores([x for x in panel if x["system"]==i],"modes",t)
                detail.append([label,t,*params,local["n"],local["accurate"],local["kept"],
                               local["misses"]["energy"],local["misses"]["overall"],local["false"],
                               local["misses"]["motion"],local["shape"]])
    p = primary
    test = p["kept"]>0 and p["false"]<min(p["misses"]["energy"],p["misses"]["overall"])
    tol = cfg["tolerances"][0]
    first,last = cfg["sizes"][:2]
    n = len(obs["rows"])
    source = s["config"]
    max_noise = number(max(v[7] for row in obs["rows"] for v in row[3:]),10)
    def joined(k):
        return ", ".join(map(str,cfg[k]))
    tables = [
        table("Harmonic pair-size errors at common acceptance counts",
              ["Panel","Total","Kept","Energy","Overall","Shape","Lost"],harm,
              f"At tolerance {tau}, Kept is the number passing energy and overall virial checks. Energy and Overall count inaccurate calculations among equally many retained. Shape counts overall passes that even the best common rescaling cannot repair. Lost counts accurate calculations outside the overall screen."),
        table("Pair-size errors at matched coverage with an inverse-distance term",
              ["Basis","Limit","Kept","Energy","Overall","Modes","Length","Lost"],match,
              f"Each comparison starts with {n} calculations. All rankings retain as many as the separate mode screen. The four middle rule columns count inaccurate retained cases. Lost counts accurate cases excluded by Modes. A case is inaccurate if any relative distance error exceeds Limit."),
        table("Which errors change when the coordinate screens replace overall balance",
              ["Basis","Limit","Swap","Out","In","Shape","E","V","M"],swaps,
              "Swap is the number replaced in each direction. Out and In count errors among those removed and added. Shape counts mode passes that common rescaling cannot repair. E, V and M count energy, overall and mode errors after matching within each parameter triple instead of across the grid.")
    ]
    methods = [
        "We considered three-dimensional internal ground states with the reduced Planck constant set to one. For purely harmonic pairs the potential is the sum of each spring coefficient times the squared separation. We reused the three-particle cases only. For each positive spring we differentiated the analytic zero-point energy with respect to that spring to obtain the exact mean squared distance. The two nonzero frequencies are the square roots of the nonzero eigenvalues of the mass-weighted potential Hessian in one spatial dimension. Each contributes three halves of its frequency.",
        f"The harmonic comparisons used {source['sizes'][0]} and {source['sizes'][1]} functions, {source['trials']} trials per addition and three groups of width windows. Primary and challenge re-use systems. Additional changes the Hamiltonians and widths. S1 File lists the masses, springs, windows and seeds. For the new runs we crossed a = {joined('a')}, b = {joined('couplings')} and m = {joined('masses')} with {len(cfg['windows'])} width windows and {len(cfg['seeds'])} seeds. We used {joined('sizes')} basis functions and {cfg['trials']} trials.",
        "The new masses are 1, 1 and m. Let x be the separation vector of particles one and two and y their midpoint relative to the third. We also write x and y for the magnitudes. Write k = b a². Pair 12 has quadratic coefficient a² − k/2 and repulsion 2 sqrt(a)/x. Both remaining pairs have quadratic coefficient k. Thus the internal potential is a² x² + 2k y² + 2 sqrt(a)/x. The reduced masses are 1/2 and 2m/(m + 2). This construction deliberately separates in these coordinates.",
        "The positive radial solution for x is proportional to (1 + sqrt(a)x) exp(−a x²/2). Substitution in the radial equation with kinetic operator minus the Laplacian gives energy 5a. We verified that energy by integrating the squared derivative and potential terms. For I(n) the integral of x to the power n times exp(−a x²) from zero to infinity, set J(n) = I(n) + 2 sqrt(a) I(n+1) + a I(n+2). Then X = J(4)/J(2) is the mean squared separation. With reduced mass u for y, frequency w = sqrt(4k/u) gives energy 3w/2 and mean square Y = 3/(2uw). The other two exact pair lengths both equal sqrt(Y + X/4) by isotropy.",
        "We multiplied three Gaussian factors, one per pair, with exponent equal to minus the squared ratio of separation to width. Each trial drew three log widths independently and uniformly within one window, in pair order 12, 13 and 23, from Python random.Random restarted at each seed. We symmetrized under exchanges preserving masses and couplings. At each addition we ranked candidates by the lower energy in the span of the candidate and current state, discarding normalized overlap pivots at or below 1e-10. We used shifted inverse iteration in nested bases. Each new S1 File row gives zero-based system and window indices and a seed, then for each size the energy, three pair lengths, rank, repulsive expectation, kinetic energy in y and estimated maximum fractional roundoff.",
        "For the later state let E be the energy, C the repulsive expectation, and Vx and Vy the quadratic expectations. We used Vx = a² X and Vy = 2k Y with the numerical mean squares, recovering Y from the average of the other two squared pair lengths minus X/4. Doubling the repulsive coefficient on the unchanged state gives C by subtraction. Halving mass m on that state changes E by the kinetic energy of particle three. In the center-of-mass frame its momentum is conjugate to y up to sign. Multiplying that change by m/u gives Ty. The remainder after subtracting potentials and Ty from E gives Tx.",
        "Dividing each coordinate dilation derivative by twice E, up to sign, gives residuals Rx = (Tx − Vx + C/2)/E and Ry = (Ty − Vy)/E. The overall score is |Rx + Ry|, the mode score is the larger absolute residual. In harmonic cases the overall score reduces to |1 − 2V/E|. Each screen also requires rank growth and the absolute energy change divided by the later energy within tolerance. Length drift uses the largest absolute fractional change in a pair length relative to the later length.",
        "For matched coverage we ranked by energy change alone or its maximum with the indicated score, smallest first. We excluded non-growing ranks from the front by assigning infinite drift. Ties follow system, window and seed order as listed. Coverage comes from the threshold on the combined overall score for harmonic systems and on the combined mode score for the new grid. A sensitivity comparison holds that count fixed within each parameter triple. Exact targets enter only evaluation. If L and H are the smallest and largest ratios of computed to exact lengths, equating 1 − sL and sH − 1 yields s = 2/(H + L) and minimum worst error (H − L)/(H + L). This is an oracle check."
    ]
    return dict(tables=tables,methods=methods,
        abstract=(f"With a repulsive inverse-distance term, {p['kept']} of {n} cases met both coordinate checks and the energy criterion when the basis grew from {first} to {last} functions. At relative tolerance {tol}, {p['false']} of these retained cases had at least one inaccurate distance. At the same count, overall balance with energy drift retained {p['misses']['overall']} inaccurate cases and energy drift alone retained {p['misses']['energy']}."),
        results=[f"The largest estimated relative roundoff contribution for the new energies or lengths was {max_noise}. This first-order diagnostic does not bound all numerical errors. Parameter-specific counts appear in S1 File."],
        supplement=[table("Within-parameter counts",["Basis","Limit","a","b","m","Total","Accurate","Kept","Energy","Overall","Modes","Length","Shape"],detail,
                          "The first three parameters define a system. Counts use within-system coverage.")],
        checks=[f"Recomputed {len(panels)*n} enlargements with independent radial energy and dilation checks."],
        audit=[f"같은 수만 통과시킨 비교에서 오류 {p['misses']['energy']}건, 전체 균형 {p['misses']['overall']}건, 좌표별 균형 {p['false']}건"],
        diagnostic="Equal coverage and coordinate residuals",criterion_met=test)
