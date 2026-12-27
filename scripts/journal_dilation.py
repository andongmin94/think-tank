"""Stress-test a convergence criterion against asymmetric analytic and numerical references."""
from itertools import product
import random

import _three_body as three
import journal_coupled as symmetric
from journal_values import require


def validate(cfg, extra, data):
    groups = [cfg["seeds"], *extra["blocks"],extra["harmonic"],*extra["repulsive"]]
    seeds = [s for group in groups for s in group]
    require(all(groups) and all(type(s) is int for s in seeds) and len(set(seeds))==len(seeds)
            and len(extra["repulsive"])==len(extra["asymmetry"])>=2
            and all(0 < d < 1 for d in extra["asymmetry"])
            and all(len(x)*len(extra["windows"]) > extra["kept"] > 0 for x in extra["repulsive"])
            and all(0 < lo < hi for lo,hi in extra["windows"])
            and len(extra["meshes"])>=3 and 0 < extra["precision"] < min(cfg["tolerances"])/100
            and extra["step"]>0 and max(cfg["couplings"])<2, "Invalid grid, seed block or acceptance count")
    for l,cells,nx,ny,box in [*extra["meshes"],extra["derivative_mesh"]]:
        require(2<=l and 1<nx<cells and ny>1 and box>0, "Invalid reference mesh")


def asymmetric(system, window, seed, cfg, delta, charge):
    a,b,m = system
    def model(mass, multiplier=1):
        spec = symmetric.model(a,b,mass,multiplier*charge)
        # The symmetric constructor aliases the two spectator-pair dictionaries.
        pairs = spec["potentials"]
        for pair,factor in (("13",1+delta),("23",1-delta)):
            pairs[pair] = dict(pairs[pair],square=b*a*a*factor)
        return three._Hamiltonian(spec)
    basis = three.Basis(model(m),1e-10,cfg["trials"])
    faster = model(m/2)
    stronger = model(m,2)
    rng = random.Random(seed)
    result = []
    for n in cfg["sizes"]:
        while len(basis.functions) < n and basis.add(lambda: three.widths(rng,*window)):
            pass
        obs = basis.observe()
        e = obs["energy"]
        repulsion = symmetric.expectation(basis,stronger)-e if charge else 0
        ty = (symmetric.expectation(basis,faster)-e)*(m+2)/2
        radii = [obs[key] for key in three.DISTANCES]
        noise = max(obs["roundoff"][key]/obs[key] for key in three.QUANTITIES)
        result.append([e,*radii,obs["size"],repulsion,ty,noise])
    return result


def collect(cfg, extra, previous, files, observations):
    import numpy
    import scipy
    from threadpoolctl import threadpool_limits
    import journal_reference as reference
    validate(cfg,extra,files)
    pairs = list(product(cfg["couplings"],cfg["masses"]))
    systems = list(product(cfg["a"],cfg["couplings"],cfg["masses"]))
    with threadpool_limits(limits=1):
        refs = reference.references(pairs,extra)
        control = [[round(float(x),10) for x in reference.harmonic(*s,extra["asymmetry"][0])]
                   for s in systems]
    def grid(systems,windows,seeds,delta=0,charge=1):
        return [[i,j,s,*(asymmetric(sys,w,s,cfg,delta,charge) if delta else symmetric.series(sys,w,s,cfg))]
                for i,sys in enumerate(systems) for j,w in enumerate(windows) for s in seeds]
    blocks = [grid(systems,cfg["windows"],seeds) for seeds in extra["blocks"]]
    harmonic = grid(systems,cfg["windows"],extra["harmonic"],extra["asymmetry"][0],0)
    coupled = [grid([(1,b,m) for b,m in pairs],extra["windows"],seeds,d)
               for seeds,d in zip(extra["repulsive"],extra["asymmetry"],strict=True)]
    return dict(numpy=numpy.__version__,scipy=scipy.__version__,references=refs,normal=control,
                blocks=blocks,harmonic=harmonic,coupled=coupled)
