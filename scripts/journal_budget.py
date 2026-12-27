"""Re-evaluate selection cost with a published score panel and a training-only outer experiment."""
from collections import Counter
from hashlib import sha256
from math import lcm
from pathlib import PurePosixPath
import random
import sys
from zipfile import ZipFile

import numpy as np
import scipy
from scipy.spatial.distance import cdist

from journal_curve import curve
import journal_selection as selection
from journal_values import require


def inputs(cfg, previous):
    published = cfg["matrices"]
    keys = [published["membership"],*[x["file"] for x in published["scores"]]]
    prior = previous["followup"]["inputs"]
    require(previous["config"]["design"] == "paired" and 6 <= cfg["splits"] <= 50
            and 2 <= cfg["samples"] <= 50000 and 0 < cfg["validation_fraction"] < 1
            and cfg["format"] == "univariate" and cfg["fixed"] in cfg["policies"]
            and 2 <= len(set(cfg["policies"])) == len(cfg["policies"])
            and set(cfg["policies"]) <= {"Centroid","NN1","NN5","Diff1","DiffMean"}
            and cfg["min_class"] >= 2 and len(keys) == len(set(keys)) and len(prior) > len(keys),
            "Check the paired panel, candidate set, validation size and repeat budget")
    return {cfg["archive"]:None, **dict(zip(keys,prior[-len(keys):],strict=True))}


def seed(cfg, name, purpose):
    return int.from_bytes(sha256(f'{cfg["seed"]}|{purpose}|{name}'.encode()).digest()[:8])


def archive(cfg, files):
    plan = cfg["matrices"]
    scores = plan["scores"]
    labels,tables = zip(*(selection.matrix(files[x["file"]]) for x in scores),strict=True)
    require(all(x == labels[0] and len(x) == cfg["splits"] for x in labels)
            and all(t.keys() == tables[0].keys() for t in tables), "Unpaired tasks or splits")
    group = selection.split(files[plan["membership"]],[x["published"] for x in scores],tables)
    fixed = [x["label"] for x in scores].index(plan["fixed"])
    output = []
    for name in sorted(tables[0]):
        rows = [t[name] for t in tables]
        scale = lcm(*(x.denominator for row in rows for x in row))
        matrix = [[int(x*scale) for x in row] for row in rows]
        values = curve(matrix,scale,np.random.default_rng(seed(cfg,name,"published")),cfg["samples"])
        output.append(dict(task=name,panel=int(name in group),scores=matrix,scale=scale,
                           fixed=100*float(selection.average(rows[fixed])),**values))
    return output


def read(stream):
    meta = {}
    for line in stream:
        ln = line.strip()
        if ln.lower() == b"@data":
            break
        if ln.startswith(b"@"):
            key,rest = ln.split(None,1)
            meta[key.lower()] = rest.lower()
    for key,value in ((b"@timestamps",b"false"),(b"@univariate",b"true"),(b"@missing",b"false"),
                      (b"@equallength",b"true")):
        if meta.get(key) != value:
            return None,key[1:].decode()
    lines = [row.strip().rsplit(b":",1) for row in stream if row.strip()]
    return (int(meta[b"@serieslength"]),lines),None


def unique(values, seen):
    """Order-preserving per-series standardization. Keep only the first standardized occurrence."""
    width,rows = values
    accepted = []
    for line,label in rows:
        arr = np.fromstring(line.decode("ascii"),sep=",")
        require(arr.size == width and np.isfinite(arr).all() and label, "Invalid numeric time series")
        arr -= arr.mean()
        norm = float(np.sqrt(np.dot(arr,arr)/width))
        if norm:
            arr /= norm
        rounded = arr.round(12)
        rounded[rounded == 0] = 0.
        key = rounded.tobytes()
        if key not in seen:
            accepted.append((arr,label))
            seen.add(key)
    return accepted


def split(labels, fraction, rng):
    valid = []
    for cls in sorted(set(labels)):
        ids = [j for j,v in enumerate(labels) if v == cls]
        valid.extend(rng.sample(ids,max(1,min(len(ids)-1,round(len(ids)*fraction)))))
    keep = sorted(set(range(len(labels)))-set(valid))
    require(len(keep)>=5, "Fewer than five inner training cases")
    return np.array(keep),np.array(sorted(valid))


def predict(train, labels, valid, distance, raw, policies):
    """All transforms use a single series. Cross-case lookup and centroids use training indices only."""
    assigned = {}
    for diff in (False,True):
        z = raw[diff]
        d = distance[diff][np.ix_(valid,train)]
        order = d.argsort(axis=1,kind="stable")[:,:5]
        nearest = labels[train[order]]
        assigned["Diff1" if diff else "NN1"] = nearest[:,0]
        if not diff:
            assigned["NN5"] = np.array([min((-n,c) for c,n in Counter(row).items())[1] for row in nearest])
        groups = np.unique(labels[train])
        centers = np.stack([z[train[labels[train]==c]].mean(axis=0) for c in groups])
        assigned["DiffMean" if diff else "Centroid"] = groups[cdist(z[valid],centers,"sqeuclidean").argmin(axis=1)]
    return [int((assigned[p] == labels[valid]).sum()) for p in policies]


def evaluate(name, train, test, cfg):
    p = cfg["policies"]
    n = len(train)
    series,cls = zip(*(train+test),strict=True)
    labels = np.array(cls)
    raw = [np.stack(series),np.diff(np.stack(series),axis=1)]
    # Distances for tuning contain no outer test arguments.
    distance = [cdist(z[:n],z[:n],"sqeuclidean") for z in raw]
    rng = random.Random(seed(cfg,name,"partition"))
    validation = []
    lengths = set()
    for _ in range(cfg["splits"]):
        keep,valid = split(cls[:n],cfg["validation_fraction"],rng)
        lengths.add(len(valid))
        validation.append(predict(keep,labels[:n],valid,distance,[z[:n] for z in raw],p))
    require(len(lengths)==1, "Unequal validation sizes")
    count = lengths.pop()
    scores = [list(row) for row in zip(*validation,strict=True)]
    # After freezing all inner selections, refit each policy on the full official training sample.
    d = [cdist(z,z[:n],"sqeuclidean") for z in raw]
    outer = predict(np.arange(n),labels,np.arange(n,len(labels)),d,raw,p)
    values = curve(scores,count,np.random.default_rng(seed(cfg,name,"outer")),cfg["samples"],(outer,len(test)))
    return dict(task=name,panel=2,scores=scores,scale=count,train=n,test=len(test),outer=outer,
                fixed=100*outer[p.index(cfg["fixed"])]/len(test),**values)


def outer(z, name, pair, cfg):
    a,b = pair
    with z.open(a) as stream:
        train,why = read(stream)
    if why:
        return None,why
    with z.open(b) as stream:
        test,why = read(stream)
    if why:
        return None,why
    width = train[0]
    n,m = len(train[1]),len(test[1])
    if width != test[0] or width > cfg["max_length"] or width < 2:
        return None,"length"
    if n > cfg["max_train"] or m > cfg["max_test"] or n*(n+m)*width > cfg["max_operations"]:
        return None,"size"
    seen = set()
    inner = unique(train,seen)
    counts = Counter(y for _,y in inner)
    if len(inner) < cfg["min_train"] or len(counts)<2 or min(counts.values())<cfg["min_class"]:
        return None,"training"
    unseen = unique(test,seen)
    if not unseen:
        return None,"empty"
    value = evaluate(name,inner,unseen,cfg)
    value.update(removed_train=n-len(inner),removed_test=m-len(unseen),width=width,classes=len(counts))
    return value,None


def collect(cfg, previous, files):
    values = archive(cfg,files)
    omitted = []
    with ZipFile(files[cfg["archive"]]) as z:
        train = sorted(x for x in z.namelist() if x.endswith("_TRAIN.ts"))
        require(train and len({PurePosixPath(x).stem[:-6] for x in train})==len(train)
                and {x[:-9]+"_TEST.ts" for x in train}=={x for x in z.namelist() if x.endswith("_TEST.ts")},
                "Match each training task to a distinct outer test file")
        for i,path in enumerate(train):
            name = PurePosixPath(path).stem[:-6]
            item,reason = outer(z,name,(path,path[:-9]+"_TEST.ts"),cfg)
            if item is None:
                omitted.append([name,reason])
            else:
                values.append(item)
            if (i+1)%20 == 0:
                print("Assessed",i+1,"tasks",file=sys.stderr,flush=True)
    return dict(rows=values,omitted=omitted,numpy=np.__version__,scipy=scipy.__version__)
