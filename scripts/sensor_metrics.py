"""Estimate a duration on a recorded grid, keeping deployment phase and storage budget separate."""
from hashlib import sha256
from io import BytesIO
from pathlib import Path
import re
from math import fsum

import numpy as np

from events import read
from journal_values import require
from _publication_files import ensure_unlinked
from retained_gaps import EscapeCodec
from retained_series import count_bounds, interpolate, rounded_bounds
import retained_rank as rank

GAPS = EscapeCodec(12, 1000, 3, 6, 6)


def triple(a, b, c):
    """Three signed 16-bit integers, including a sum of twelve signed ticks when requested."""
    samples = np.stack((a, b, c), axis=-1)
    wire = samples.astype("<i2").tobytes()
    out = np.frombuffer(wire, "<i2").reshape(samples.shape).astype(np.int64)
    require(np.array_equal(samples, out) and len(wire) == a.size*6, "Signed triple overflow")
    return out


def four(samples):
    """Four unsigned 12-bit fields in a little-endian 48-bit frame."""
    z = samples.reshape(-1, 4)+1000
    bits = 12*np.arange(4)
    data = (z << bits).sum(1).astype("<u8").view("u1").reshape(-1, 8)[:, :6].tobytes()
    words = np.pad(np.frombuffer(data, "u1").reshape(-1, 6), ((0, 0), (0, 2))).view("<i8")
    out = ((words >> bits) & 4095)-1000
    require(np.array_equal(z, out+1000), "Misaligned 12-bit fields")
    return out.reshape(samples.shape)


def sparse(x, step):
    series = x.reshape(len(x), -1)
    starts = []
    for phase in range(step):
        sampled = series[:, phase::step]
        if step == 4:
            a, b, c = sampled.reshape(-1, 3).T
            decoded = triple(a, b, c).reshape(sampled.shape)
        else:
            decoded = four(sampled)
        starts.append(interpolate(decoded, step, phase))
    return np.stack(starts, axis=1)


def schedules(x, q, pred):
    """All starts are fixed within a case. The endpoint extension uses the nearest knot."""
    series = x.reshape(len(x), -1)
    signal = series < q
    observed = signal.sum(1)
    counts = (pred < 4*q).sum(2)
    absolute = abs(counts-observed[:, None])
    transitions = np.count_nonzero(signal[:, 1:] != signal[:, :-1], axis=1)
    require((absolute <= 3*transitions[:, None]).all(), "A crossing bound was violated")
    return counts


def midpoint(interval):
    lo, hi, valid = interval
    require(valid.all(), "No feasible count")
    return (lo+hi)/2


def measurements(x, qs):
    """Return decoded counts, all fixed starts and a portable fingerprint for a second implementation."""
    n = len(x)
    shape = x.shape[:2]
    low, high, total = x.min(2), x.max(2), x.sum(2)
    lin = sparse(x, 4)
    quarter = (sparse(x, 3)+1)//3
    paa = four((x.reshape(-1, 4, 3).sum(2)+1)//3)
    mm = triple(low, high, (total+6)//12)
    sm = triple(low, high, total)
    escape = GAPS.encode(x)
    adaptive = rank.encode(x)
    fixed = rank.encode(x, fixed=True)
    scaled, cell_min, cell_max = rank.scaled(x)
    require(len(escape) == len(adaptive) == len(fixed) == 6*low.size, "Not a six-byte frame")
    dec = rank.decode(adaptive)
    coarse = rank.decode(fixed)
    loss = rank.audit(x, dec)
    base = rank.audit(x, coarse)
    audit = dict(words=sha256(adaptive).hexdigest(), modes=np.bincount(dec[0], minlength=3).tolist(),
                 integrated=[int(loss.sum()), int(base.sum()), int((high-low).sum())])
    results = []
    widths = {}
    for q in qs:
        obs = (x < q).sum(2)
        gt = obs.sum(1)
        left, right = rank.bounds(dec, q)
        a, b = rank.bounds(coarse, q)
        require(((a <= left) & (right <= b) & (left <= obs.ravel()) & (obs.ravel() <= right)
                & (right-left <= 2)).all(), "Invalid count certificate")
        widths[q] = (left.reshape(shape).sum(1), right.reshape(shape).sum(1))
        scale_lo = (cell_max<q).sum((1,2))
        scale_hi = (cell_min<q).sum((1,2))
        if q == qs[0]:
            audit["widths"] = (widths[q][1]-widths[q][0], (b-a).reshape(shape).sum(1), scale_hi-scale_lo)
            audit["transition_total"] = int(np.count_nonzero(np.diff((x<q).reshape(n,-1),axis=1)))
        rounded = midpoint(rounded_bounds(mm[...,0], mm[...,1], mm[...,2], size=12, cutoff=q))
        summed = midpoint(count_bounds(sm[...,0], sm[...,1], sm[...,2], sm[...,2], size=12, cutoff=q))
        predictions = dict(
            Linear=schedules(x, q, lin), Qround=(quarter < q).sum(2),
            Mean=rounded.sum(1)[:, None], Sum=summed.sum(1)[:, None],
            PAA=(paa < q).reshape(n, -1).sum(1)[:, None]*3,
            Escape=GAPS.counts(escape, q).reshape(shape).sum(1)[:, None],
            Scale=(scaled < q).sum((1,2))[:, None],
            Cell=((scale_lo+scale_hi)/2)[:,None],
            Five=((a+b)/2).reshape(shape).sum(1)[:, None],
            Nested=((left+right)/2).reshape(shape).sum(1)[:, None])
        results.append((gt, predictions, ((obs > 0) & (obs < 12)).any(1)))
    center = qs[0]
    offsets = [q-center for q in qs if q > center and 2*center-q in widths]
    if offsets:
        u = min(offsets)
        audit["offset"] = u
        audit["envelope"] = int((widths[center+u][1]-widths[center-u][0]).sum())
    return results, audit


def phase_table(errors, mask, cutoff, strict=False):
    lin = errors["Linear"][mask]
    decision = np.greater if strict else np.greater_equal
    averaged = decision(lin.mean(1), cutoff)
    fixed = decision(lin, cutoff)
    comparator = decision(errors["Mean"][mask,0], cutoff)
    extra = (fixed & ~averaged[:,None]).sum(0)
    lost = (averaged[:,None] & ~fixed).sum(0)
    require(np.array_equal(averaged.sum()+extra-lost, fixed.sum(0)), "Inconsistent phase gap")
    return np.array([mask.sum(), averaged.sum(), comparator.sum(), *fixed.sum(0), *extra, *lost], dtype=np.int64)


def per_source(x, minutes, p, plan):
    step = plan["minutes"]
    data, audit = measurements(x, p["thresholds"])
    rows = []
    for i, (gt, pred, events) in enumerate(data):
        if p["side"] == "ge":
            total = x.shape[1]*12
            gt = total-gt
            pred = {name: total-arr for name, arr in pred.items()}
        errors = {name: step*abs(arr-gt[:,None]) for name, arr in pred.items()}
        means = {name: v.mean(0).tolist() for name, v in errors.items()}
        counts = [phase_table(errors, events, c) for c in plan["cutoffs"]]
        if i == 0:
            audit["pair_days"] = {}
            for name in ("Five", "Escape", "Scale"):
                delta = errors["Nested"][:,0]-errors[name][:,0]
                audit["pair_days"][name] = [int(test.sum()) for test in (delta < 0, delta == 0, delta > 0)]
            valid = minutes >= 0
            require(valid.all() or not valid.any(), "Minute target must be available for every case or none")
            if valid.all():
                audit["fine_reference"] = {name: float(abs(v*step-minutes[:,None]).mean())
                                           for name, v in pred.items()}
                audit["fine_reference"]["Grid"] = float(abs(gt*step-minutes).mean())
            # A one-sided cutoff at 15 is separate from >= 15.
            if 15 in plan["cutoffs"]:
                audit["over15"] = phase_table(errors, events, 15, True)
            audit["tail"] = {name: int((v >= plan["cutoffs"][0]).sum())
                             for name, v in errors.items() if v.shape[1] == 1}
            audit["crossings"] = int(events.sum())
            audit["all_cases"] = phase_table(errors, np.ones(len(x),dtype=bool), plan["cutoffs"][0])
            audit["frame_bound"] = float(errors["Nested"].max())
        rows.append((means, counts))
    return rows, audit


def phase_summary(arr):
    counts = np.asarray(arr, dtype=np.int64).sum(0)
    events, first, reference = (int(x) for x in counts[:3])
    fixed, extra, lost = (x.tolist() for x in np.split(counts[3:], 3))
    hit = first < reference < min(fixed)
    return dict(events=events, first=first, reference=reference, fixed=fixed, extra=extra, lost=lost,
                result="untested" if not events else "met" if hit else "failed")


def paired_delta(values):
    a = np.asarray(values)
    total = fsum(a)
    mean = total / len(a)
    loo = (total-a)/(len(a)-1) if len(a) > 1 else np.array([])
    return dict(mean=mean, lower=float(loo.min()) if loo.size else None,
                upper=float(loo.max()) if loo.size else None,
                improved=int((a<0).sum()), ties=int((a==0).sum()), worse=int((a>0).sum()))


def combine(plan, panel, rows, kept):
    data, audits = zip(*rows, strict=True)
    scores = []
    for k, q in enumerate(panel["thresholds"]):
        means, counts = zip(*(site[k] for site in data), strict=True)
        by_unit = {name: np.asarray([m[name] for m in means]) for name in means[0]}
        base = by_unit["Nested"][:,0]
        contrasts = {name: paired_delta(base-a.mean(1)) for name,a in by_unit.items() if name != "Nested"}
        tests = {}
        for j,c in enumerate(plan["cutoffs"]):
            count = [entry[j] for entry in counts]
            tests[str(c)] = phase_summary(count)
            if j == 0:
                tests[str(c)]["omitting_site"] = sum(
                    phase_summary(count[:r]+count[r+1:])["result"] == "met" for r in range(len(count))
                ) if len(count) > 1 else None
        scores.append(dict(threshold=q, mae={m: float(x.mean()) for m,x in by_unit.items()},
                           fixed={m: x.mean(0).tolist() for m,x in by_unit.items() if x.shape[1]>1},
                           paired=contrasts, phase=tests))
    main = scores[0]
    primary = main["phase"][str(plan["cutoffs"][0])]
    budget = all(main["paired"][key]["mean"] < 0 for key in ("Five","Escape"))
    total = sum(kept)
    cert = {}
    for idx,label in enumerate(("Nested","Five","Scale")):
        widths = np.concatenate([s["widths"][idx] for s in audits])
        cert[label] = dict(exact=int((widths==0).sum()), within_one=int((widths<=2).sum()),
                           max_width=int(widths.max()), sum_width=int(widths.sum()))
    if "offset" in audits[0]:
        cert["offset"] = audits[0]["offset"]
        cert["envelope"] = sum(a["envelope"] for a in audits)
    require(len(set("fine_reference" in a for a in audits)) == 1, "Mixed reference availability across units")
    result = dict(name=panel["name"], sites=len(rows), cases=total, blocks=total*plan["blocks"],
                  certificates=cert, transitions=sum(s["transition_total"] for s in audits),
                  pair_days={m: np.sum([a["pair_days"][m] for a in audits],axis=0).tolist()
                             for m in audits[0]["pair_days"]},
                  events=primary["events"], reversal=primary["result"], budget="met" if budget else "failed",
                  modes=np.sum([s["modes"] for s in audits],axis=0).tolist(), scores=scores,
                  integrated=np.sum([a["integrated"] for a in audits],axis=0).tolist(),
                  worst=max(a["frame_bound"] for a in audits),
                  all_cases=phase_summary([s["all_cases"] for s in audits]),
                  tails={m: sum(s["tail"][m] for s in audits) for m in audits[0]["tail"]})
    if 15 in plan["cutoffs"]:
        result["over15"] = phase_summary([s["over15"] for s in audits])
    if all("fine_reference" in a for a in audits):
        result["fine_reference"] = {name: float(np.mean([s["fine_reference"][name] for s in audits]))
                                    for name in audits[0]["fine_reference"]}
    return result


def challenges():
    """Finite, reproducible checks of all binary patterns and two sharp witnesses."""
    words = ((np.arange(4096)[:,None] >> np.arange(12)) & 1).astype(np.int64)
    counts = schedules(words, 1, sparse(words,4))
    bad = abs(counts-(words<1).sum(1)[:,None])
    transitions = np.count_nonzero(np.diff(words,axis=1),axis=1)
    witness = np.array([[-4]+[1]*11])
    sharp = int(schedules(witness,0,sparse(witness,4))[0,0])-1
    # Wide mode, ranks 1 and 4 enclose two missing readings.
    pair = np.array([[-1000]*i+[1000]*(12-i) for i in (1,3)])
    same = rank.encode(pair)
    lo,hi = rank.bounds(rank.decode(same),0)
    require(sharp == 3 and same[:6] == same[6:] and list(lo)==[1,1] and list(hi)==[3,3],
            "Could not reproduce an extremal case")
    return dict(binary_checks=int(bad.size), positive_tight=int(np.sum((bad==3*transitions[:,None]) & (bad>0))),
                sharp=sharp, repeated_word=same[:6].hex(),
                bits={key:[(rank.messages(12,2001,s,endpoints=keep)-1).bit_length() for s in (1,2,3)]
                      for key,keep in (("free",False),("extrema",True))})


def measure(plan, path):
    manifest = read(path)
    sources = manifest["sources"]
    expected = [(p["name"],site) for p in plan["panels"] for site in p["sites"]]
    require([(r["panel"],r["site"]) for r in sources] == expected, "Use all locked sources in the specified order")
    by_site = iter(sources)
    seen, fingerprints, observations = set(), set(), set()
    results, files = [], []
    for panel in plan["panels"]:
        rows, kept = [], []
        for site in panel["sites"]:
            record = next(by_site)
            filename = record["file"]
            require(Path(filename).name == filename and re.fullmatch(r"[A-Za-z0-9_-]+\.csv", filename),
                    "Use plain CSV names from the manifest directory")
            file = path.parent/filename
            ensure_unlinked(file)
            raw = file.read_bytes()
            fingerprint = sha256(raw).hexdigest()
            require(filename.casefold() not in seen and (not raw or fingerprint not in fingerprints),
                    "Repeated observations or file")
            fingerprints.add(fingerprint)
            seen.add(filename.casefold())
            entry = dict(record, matrix_sha256=fingerprint)
            files.append(entry)
            require(bool(re.fullmatch("[a-f0-9]{64}",record["source_sha256"])), "Missing raw source digest")
            require(type(record["kept"]) is int and type(record["scheduled"]) is int
                    and 0 <= record["kept"] <= record["scheduled"], "Check complete-case counts")
            if not raw:
                require(record["kept"] == 0, "Incomplete source")
                continue
            require(re.fullmatch(rb"[-0-9,\r\n]+", raw), "Use signed integer CSV fields without headers")
            matrix = np.loadtxt(BytesIO(raw), dtype=np.int64, delimiter=",", ndmin=2)
            x = matrix[:,2:]
            minutes = matrix[:,1]
            require(x.shape == (record["kept"],plan["blocks"]*12) and len(set(matrix[:,0])) == len(x)
                    and np.all((x>=-1000)&(x<=1000)) and np.all((minutes>=-1)&(minutes<=x.shape[1]*plan["minutes"])),
                    "Invalid tick grid, repeated case or minute reference")
            identifiers = {(panel["network"].strip().casefold(),site.casefold(),int(t)) for t in matrix[:,0]}
            require(observations.isdisjoint(identifiers), "Repeated observation within a network and site")
            observations.update(identifiers)
            if len(x) >= panel["min_cases"]:
                detail, audit = per_source(x.reshape(len(x),-1,12),minutes,panel,plan)
                rows.append((detail,audit))
                kept.append(len(x))
                entry["words_sha256"] = audit["words"]
                entry["mae"] = {name: float(np.mean(v)) for name,v in detail[0][0].items()}
        require(len(rows) >= panel["min_sites"], "Insufficient independent sites for "+panel["name"])
        results.append(combine(plan, panel, rows, kept))
    report = dict(sources=files,panels=results,manifest=sha256(path.read_bytes()).hexdigest(), checks=challenges(),
                  exploratory=["Scale", "Cell", "pair_days", "certificates", "transitions"],
                  protocol_counts=dict(block=12, bits=48, starts=4, codewords=sum(rank.SIZES)))
    if "temporal" in plan:
        trial = plan["temporal"]
        a,b = trial["candidate"], trial["comparator"]
        diffs = [s["mae"][a]-s["mae"][b] for s in files if s["panel"] == trial["name"] and "mae" in s]
        paired = paired_delta(diffs)
        report["temporal"] = dict(name=trial["name"],candidate=a,comparator=b,paired=paired,
                                  result="met" if paired["mean"] < 0 else "failed")
    return report
