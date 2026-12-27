"""Repeat training-only selection using a precomputed stable neighbour ordering."""
from pathlib import PurePosixPath
import random
from zipfile import ZipFile

import numpy as np
from scipy.spatial.distance import cdist

import journal_budget as budget
from journal_values import require


def validate(cfg, extra, data):
    seeds = extra["seeds"]
    groups = [item for family in extra["families"] for item in family]
    require(len(groups) == len(set(groups)) and all(isinstance(t,str) and t for t in groups)
            and len(seeds) == len(set(seeds)) and cfg["seed"] not in seeds
            and all(type(s) is int and s >= 0 for s in seeds) and 0 < extra["explored"] < len(seeds)
            and extra["budgets"] == sorted(set(extra["budgets"]))
            and extra["budgets"][0] == 1 and extra["budgets"][-1] == cfg["splits"]-1
            and 0 < extra["material"] <= 100, "Use unique seeds, disjoint families and nested budgets")


def experiment(name, train, test, cfg, reference, extra):
    n = len(train)
    series, labels = zip(*train,strict=True)
    y = np.array(labels)
    raw = [np.stack(series), np.diff(np.stack(series),axis=1)]
    # Ties keep original training order even after the holdout indices are removed.
    ranks = [np.argsort(cdist(x,x,"sqeuclidean"),axis=1,kind="stable") for x in raw]
    classes, codes = np.unique(y,return_inverse=True)
    groups = [np.flatnonzero(codes==i).tolist() for i in range(len(classes))]
    lengths = [max(1,min(len(g)-1,round(cfg["validation_fraction"]*len(g)))) for g in groups]
    require(sum(lengths) == reference["scale"] and n == reference["train"]
            and len(test) == reference["test"], "The task split changed")
    def draw(rng):
        sample = [v for g,k in zip(groups,lengths,strict=True) for v in rng.sample(g,k)]
        val = np.sort(sample)
        train_only = np.ones(n,dtype=bool)
        train_only[val] = False
        answers = {}
        for j,x in enumerate(raw):
            order = ranks[j][val]
            nn = codes[order[train_only[order]].reshape(len(val),-1)[:,:5]]
            centers = np.stack([x[train_only & (codes==c)].mean(axis=0) for c in range(len(classes))])
            answers["DiffMean" if j else "Centroid"] = cdist(x[val],centers,"sqeuclidean").argmin(axis=1)
            answers["Diff1" if j else "NN1"] = nn[:,0]
            if not j:
                offset = len(classes)*np.arange(len(val))[:,None]
                votes = np.bincount((nn+offset).ravel(),minlength=len(classes)*len(val))
                answers["NN5"] = votes.reshape(len(val),-1).argmax(axis=1)
        return [int((answers[p]==codes[val]).sum()) for p in cfg["policies"]]
    matrices = []
    for seed in [cfg["seed"], *extra["seeds"]]:
        rng = random.Random(budget.seed(dict(cfg,seed=seed),name,"partition"))
        values = [draw(rng) for _ in range(cfg["splits"])]
        matrices.append([list(row) for row in zip(*values,strict=True)])
    require(matrices[0] == reference["scores"], "Independent validation counts changed on "+name)
    # Outer scores never enter tuning. All repeats use the same refit and the same holdout.
    series, labels = zip(*(train+test),strict=True)
    raw = [np.stack(series), np.diff(np.stack(series),axis=1)]
    distance = [cdist(x,x[:n],"sqeuclidean") for x in raw]
    outer = budget.predict(np.arange(n),np.array(labels),np.arange(n,len(labels)),distance,raw,cfg["policies"])
    require(outer == reference["outer"], "Outer refit changed on "+name)
    return dict(task=name, scores=matrices[1:])


def collect(cfg, extra, previous, files, observations):
    validate(cfg,extra,files)
    tasks = {r["task"]:r for r in observations["rows"] if r["panel"]==2}
    rows = []
    with ZipFile(files[cfg["archive"]]) as z:
        for name in sorted(s for s in z.namelist() if s.endswith("_TRAIN.ts")):
            task = PurePosixPath(name).stem[:-6]
            if task not in tasks:
                continue
            sets, seen = [], set()
            for member in (name,name[:-9]+"_TEST.ts"):
                with z.open(member) as stream:
                    data,reason = budget.read(stream)
                require(reason is None,"An eligible task became unreadable")
                sets.append(budget.unique(data,seen))
            rows.append(experiment(task,*sets,cfg,tasks[task],extra))
    require(len(tasks)==len({r["task"] for r in rows})==len(rows), "Unmatched outer experiments")
    return dict(rows=rows)
