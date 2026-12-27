"""Nested Gaussian calculations for a separable oscillator with a repulsive pair."""
from itertools import product
import math
import random

import _three_body as three
from journal_values import positive, require


def inputs(cfg, previous):
    require(set(cfg) == {"a","masses","couplings","windows","sizes","seeds","trials","tolerances"}
            and all(cfg[k] and len(set(cfg[k])) == len(cfg[k]) for k in cfg if k not in ("trials", "windows"))
            and all(positive(x) for k in ("a","masses","couplings","tolerances") for x in cfg[k])
            and max(cfg["couplings"]) <= 2 and all(type(x) is int for x in cfg["seeds"])
            and type(cfg["trials"]) is int and 0 < cfg["trials"] <= 500
            and len(cfg["sizes"]) >= 2 and cfg["sizes"] == sorted(cfg["sizes"])
            and all(type(x) is int and 1 <= x <= 200 for x in cfg["sizes"])
            and cfg["windows"] and all(positive(lo) and positive(hi) and lo < hi for lo,hi in cfg["windows"])
            and len({tuple(w) for w in cfg["windows"]}) == len(cfg["windows"]), "Invalid dilation design")
    return {}


def model(a, ratio, m, strength=1):
    k = ratio*a*a
    pair = dict(inverse=0, linear=0, square=k)
    return dict(masses=[1,1,m], potentials={
        "12": dict(inverse=strength*2*math.sqrt(a), linear=0, square=a*a-k/2),
        "13": pair, "23": pair})


def expectation(basis, h):
    """Evaluate an operator on the current state without perturbing or refitting it."""
    require(h.group == basis.h.group, "Operator changes basis symmetry")
    rows = [h.column(basis.functions[:i+1], f)[1] for i,f in enumerate(basis.functions)]
    return three._dot(basis.state, three._full(rows, basis.state))


def series(system, window, seed, cfg):
    a,r,m = system
    basis = three.Basis(three._Hamiltonian(model(a,r,m)), 1e-10, cfg["trials"])
    double = three._Hamiltonian(model(a,r,m,2))
    faster = three._Hamiltonian(model(a,r,m/2))
    rng = random.Random(seed)
    steps = []
    for size in cfg["sizes"]:
        while len(basis.functions) < size and basis.add(lambda: three.widths(rng,*window)):
            pass
        row = basis.observe()
        e = row["energy"]
        coulomb = expectation(basis,double)-e
        ty = (expectation(basis,faster)-e)*(m+2)/2
        radii = [row[key] for key in three.DISTANCES]
        require(math.isclose(*radii[1:], rel_tol=1e-8) and min(coulomb,ty) > 0,
                "Invalid kinetic, interaction or symmetry check")
        uncertainty = max(row["roundoff"][key]/row[key] for key in three.QUANTITIES)
        steps.append([e, *radii, row["size"], coulomb, ty, uncertainty])
    return steps


def collect(cfg, previous, files):
    systems = list(product(cfg["a"], cfg["couplings"], cfg["masses"]))
    rows = []
    for i,system in enumerate(systems):
        for j,window in enumerate(cfg["windows"]):
            for seed in cfg["seeds"]:
                rows.append([i,j,seed,*series(system,window,seed,cfg)])
    return dict(rows=rows)
