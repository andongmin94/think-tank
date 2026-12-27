"""Shared paired-effect diagnostics. A unit contributes once, including to each control."""
from collections import defaultdict
import csv
from decimal import Decimal, DecimalException
from math import fsum, isfinite
from pathlib import Path
from statistics import fmean, median

from journal_compare import direction
from journal_values import number, require


def paired(reference, candidate, *, weights=None, groups=None, loss=0, minimize=False):
    """All summaries use the same paired support. Positive changes always favour the candidate."""
    sign = -1 if minimize else 1
    delta = [sign*(y-x) for x,y in zip(reference,candidate,strict=True)]
    return _summary(delta,weights=weights,groups=groups,loss=loss)


def _summary(delta, *, weights=None, groups=None, loss=0):
    require(delta and all(isfinite(v) for v in delta) and 0 <= loss < float("inf"), "Supply finite paired values")
    weights = [1]*len(delta) if weights is None else list(weights)
    groups = range(len(delta)) if groups is None else groups
    by_group = defaultdict(list)
    for value,weight,key in zip(delta,weights,groups,strict=True):
        require(isfinite(weight) and weight > 0 and key is not None and key != "", "Missing group or invalid weight")
        by_group[key].append(value)
    grouped = [fmean(g) for g in by_group.values()]
    n = len(delta)
    gain = fmean(delta)
    weighted, balanced = fmean(delta,weights),fmean(grouped)
    signs = [direction(v) for v in delta]
    adverse = [-v for v in delta if direction(v)<0]
    total = fsum(grouped)
    deleted = [(total-x)/(len(grouped)-1) for x in grouped] if len(grouped)>1 else []
    return dict(n=n,groups=len(grouped),mean=gain,weighted=weighted,balanced=balanced,
                wins=signs.count(1),ties=signs.count(0),losses=len(adverse),
                large=sum(x>loss for x in adverse),worst=max(adverse,default=0),
                median_loss=median(adverse) if adverse else None,
                lo=min(deleted,default=None),hi=max(deleted,default=None),
                sensitive=len({direction(x) for x in (gain,weighted,balanced)})>1,
                fragile=any(direction(x)!=direction(balanced) for x in deleted))


def influence(changes, weights, groups):
    """Leave out all rows of one unit at once, preserving the other rows' original weights."""
    parts = defaultdict(list)
    for change, weight, key in zip(changes, weights, groups, strict=True):
        require(isfinite(change) and isfinite(weight) and weight > 0, "Check paired weights")
        parts[key].append((change*weight,weight))
    masses = {k:(fsum(x for x,w in items),fsum(w for x,w in items)) for k,items in parts.items()}
    total = fsum(x for x,w in masses.values())
    weight = fsum(w for x,w in masses.values())
    omitted = {}
    if len(masses)>1:
        for k,(x,w) in masses.items():
            # Directly sum the remainder when one unit dominates the denominator.
            if w > weight/2:
                rest = [v for name,v in masses.items() if name!=k]
                omitted[k] = fsum(v for v,_ in rest)/fsum(n for _,n in rest)
            else:
                omitted[k] = (total-x)/(weight-w)
    return total,weight,omitted


def cost_ratio(primary, secondary):
    """Linear loss crossover for two contrasts measured on the same support."""
    if direction(primary)*direction(secondary) != -1:
        return None
    return -secondary/primary


def tolerance_counts(values,limits):
    """Classify the same signed effects at each stated absolute tolerance, including both boundaries."""
    require(isinstance(limits,list) and limits and all(type(v) in (int,float) and isfinite(v) and v>=0
            for v in limits) and limits==sorted(set(limits)), "Use increasing nonnegative finite tolerances")
    values = list(values)
    require(all(isfinite(v) for v in values),"Use finite signed differences")
    return [dict(limit=t,negative=sum(v < -t for v in values),tied=sum(abs(v)<=t for v in values),
                 positive=sum(v>t for v in values)) for t in limits]


def audit(rows, *, minimize=False, loss=0, tolerances=None):
    """Discover supported sensitivity checks from matched columns. No row text enters the report."""
    require(rows and type(minimize) is bool,"Choose a direction and supply matched rows")
    available = set(rows[0])
    allowed = {"weight","group"} | {pre+c for pre in ("","controlled_","secondary_")
                                   for c in ("reference","candidate")}
    require(all(set(row)==available for row in rows) and {"reference","candidate"}<=available<=allowed,
            "Use the paired measurements and optional weight and group columns only")
    options = dict(loss=loss)
    if "weight" in available:
        options["weights"] = [float(row["weight"]) for row in rows]
    if "group" in available:
        options["groups"] = [row["group"] for row in rows]
    results, changes = {}, {}
    for key in ("main","controlled","secondary"):
        prefix = "" if key=="main" else key+"_"
        cols = [prefix+s for s in ("reference","candidate")]
        if not available.intersection(cols):
            continue
        require(set(cols)<=available, "A sensitivity comparison needs both columns")
        # Subtract the decimal CSV entries before converting the effect to float.
        # Otherwise 0.4 - 0.3 falls outside the inclusive 0.1 boundary.
        left,right = cols if minimize else reversed(cols)
        try:
            changes[key] = [float(Decimal(str(r[left]))-Decimal(str(r[right]))) for r in rows]
        except DecimalException as exc:
            raise ValueError("Supply finite decimal measurements") from exc
        results[key] = _summary(changes[key],**options)
        if tolerances is not None:
            results[key]["tolerances"] = tolerance_counts(changes[key],tolerances)
    warnings = []
    main = results["main"]
    weights = options.get("weights",[1]*len(rows))
    if "controlled" in results:
        main["magnitude_change"] = abs(results["controlled"]["weighted"])-abs(main["weighted"])
    for name,groups in (("unit",range(len(rows))),("group",options.get("groups"))):
        if groups is None:
            continue
        _,_,drop = influence(changes["main"],weights,groups)
        if drop:
            main["drop_"+name] = [min(drop.values()),max(drop.values())]
            label = "비교 단위" if name=="unit" else "집단"
            if any(direction(v)!=direction(main["weighted"]) for v in drop.values()):
                warnings.append(f"{label} 하나를 빼면 가중 평균 차이의 방향이 달라집니다.")
            if "controlled" in results:
                _,_,adjusted = influence(changes["controlled"],weights,groups)
                # The same omitted unit must be used on both sides of the absolute comparison.
                delta = [abs(adjusted[k])-abs(v) for k,v in drop.items()]
                baseline = direction(main["magnitude_change"])
                lost = sum(direction(v)!=baseline for v in delta)
                main["joint_"+name] = dict(n=len(delta),low=min(delta),high=max(delta),changed=lost,
                                          reversed=sum(direction(v)*baseline<0 for v in delta))
                if lost:
                    warnings.append(f"{label} 하나를 두 조건에서 함께 빼면 {len(delta)}건 중 {lost}건에서 "
                                    "평균 차이의 크기가 줄었는지에 대한 판단이 달라집니다.")
    if main["losses"]:
        warnings.append(f"비교 단위 {main['n']}개 중 {main['losses']}개에서 악화됐습니다. 최대 손실은 {number(main['worst'])}입니다.")
    if main["sensitive"]:
        warnings.append("가중치를 바꾸면 평균 차이의 방향이 달라집니다.")
    if main["fragile"]:
        warnings.append("한 집단을 빼면 집단별 평균 차이의 방향이 달라집니다.")
    if "controlled" in results:
        controlled = results["controlled"]
        main["control_shift"] = controlled["mean"]-main["mean"]
        if direction(controlled["mean"]) != direction(main["mean"]):
            warnings.append("같은 단위에서 조건을 맞추면 결론의 방향이 달라집니다.")
    if "secondary" in results:
        main["both_worse"] = sum(direction(a)<0 and direction(b)<0
                                 for a,b in zip(changes["main"],changes["secondary"],strict=True))
        if main["both_worse"]:
            warnings.append(f"두 지표가 함께 나빠진 비교가 {main['both_worse']}개 있습니다.")
        ratio = cost_ratio(main["weighted"],results["secondary"]["weighted"])
        if ratio is not None:
            main["cost_ratio"] = ratio
            side = "크면" if main["weighted"]>0 else "작으면"
            warnings.append(f"두 지표의 가중 평균에 선형 비용을 적용하면 첫 지표의 단위 비용이 "
                            f"둘째의 {number(ratio,6)}배보다 {side} 후보가 유리합니다.")
    return dict(comparisons=results,warnings=warnings)


def local(path):
    """Use a JSON specification and a local paired CSV, without account or network access."""
    import json
    from _publication_files import ensure_unlinked
    ensure_unlinked(path)
    doc = json.loads(path.read_text(encoding="utf-8-sig"))
    require({"csv","minimize","loss"}<=set(doc)<={"csv","minimize","loss","tolerances"}
            and type(doc["loss"]) in (int,float) and ("tolerances" not in doc or isinstance(doc["tolerances"],list)),
            "Supply csv, minimize and loss")
    file = Path(doc["csv"])
    require(file.is_absolute() and file.suffix.lower()==".csv" and file.is_file(),"Choose an absolute CSV file")
    ensure_unlinked(file)
    with file.open("r",encoding="utf-8-sig",newline="") as stream:
        reader = csv.DictReader(stream)
        require(reader.fieldnames and len(reader.fieldnames)==len(set(reader.fieldnames)), "Repeated or absent columns")
        rows = list(reader)
    require(all(None not in row and None not in row.values() for row in rows), "Check CSV field counts")
    result = audit(rows,minimize=doc["minimize"],loss=doc["loss"],tolerances=doc.get("tolerances"))
    lines = [f"{name} · 단위 {x['n']}개 · 개선/동률/악화 {x['wins']}/{x['ties']}/{x['losses']} · "
             f"평균 {number(x['mean'])} · 가중 평균 {number(x['weighted'])} · 집단 평균 {number(x['balanced'])} · "
             f"기준 초과 손실 {x['large']}개" for name,x in result["comparisons"].items()]
    primary = result["comparisons"]["main"]
    for name,record in result["comparisons"].items():
        for band in record.get("tolerances",[]):
            lines.append(f"{name} · 허용차 ±{band['limit']}에서 개선/범위 안/악화 "
                         f"{band['positive']}/{band['tied']}/{band['negative']}")
    if "magnitude_change" in primary:
        lines.append("조건을 맞춘 뒤 두 방법 간 가중 평균 차이의 절댓값 변화 "
                     f"{number(primary['magnitude_change'],7)} · 음수면 격차가 줄었습니다.")
        for key,label in (("joint_unit","단위"),("joint_group","집단")):
            if key in primary:
                band = primary[key]
                lines.append(f"같은 {label}을 하나씩 제외한 범위 {number(band['low'],7)} ~ {number(band['high'],7)} "
                             f"· 방향 변화 {band['changed']}/{band['n']} · 부호 반전 {band['reversed']}건")
    return dict(kind="paired",article="짝지은 비교의 민감도 검사",requests=0,token=None,references=0,
                records=len(rows),errors=[],notes=lines+result["warnings"],author_checks=[],next_stage=None,
                accepted_as_written=False,corrections_verified=False,current_code=True,paired=result)
