"""Fixed-budget threshold measurements with an identified reference and a new sensor channel."""
from pathlib import Path
import re

from _publication_files import digest_file, ensure_unlinked
from events import read
from journal_analysis import signed
from journal_round import utc, project_packages
from journal_values import require
from study_replication import checked


def validate(plan):
    require(plan["block"] == 12 and plan["bits"] == 48, "Use twelve integer readings and a six-byte record")
    require(type(plan["minutes"]) is int and 1 <= plan["minutes"] <= 60
            and type(plan["blocks"]) is int and 1 <= plan["blocks"] <= 1440, "Specify the case and grid length")
    require(isinstance(plan["cutoffs"], list) and plan["cutoffs"]
            and all(type(k) is int and k > 0 for k in plan["cutoffs"])
            and len(set(plan["cutoffs"])) == len(plan["cutoffs"]), "Specify distinct positive loss cutoffs")
    require(all(isinstance(plan[k], str) and len(plan[k].strip()) >= 20 for k in
                ("question", "assumptions", "decision", "budget_test", "scope")), "Document decisions before capture")
    ids, groups = set(), {"reference": set(), "external": set()}
    for p in plan["panels"]:
        key = p["name"]
        require(re.fullmatch(r"[A-Za-z][A-Za-z0-9_-]{0,39}", key) and key.casefold() not in ids,
                "Give panels unique short names")
        ids.add(key.casefold())
        require(p["role"] in groups and all(p[k].strip() for k in
                ("network", "sensor", "unit", "grid", "screen", "period")), "Describe the sensor, period and units")
        tags = groups[p["role"]]
        tags.add((p["network"].strip().casefold(), p["sensor"].strip().casefold()))
        require(p["side"] in ("lt", "ge") and p["thresholds"] and len(set(p["thresholds"])) == len(p["thresholds"])
                and all(type(q) is int and -1000 < q <= 1000 for q in p["thresholds"]),
                "Select a primary tick boundary followed by any sensitivity boundaries")
        require(isinstance(p["sites"], list) and p["sites"] and len(set(p["sites"])) == len(p["sites"])
                and all(re.fullmatch(r"[A-Za-z0-9_-]{1,48}", key) for key in p["sites"])
                and type(p["min_cases"]) is int and p["min_cases"] >= 1 and 1 <= p["min_sites"] <= len(p["sites"]),
                "Specify candidate sources and inclusion limits")
    for i in (0, 1):
        a, b = ({v[i] for v in data} for data in groups.values())
        require(a and b and a.isdisjoint(b), "The external sensor and network must differ from the reference")


def engine():
    return {f: digest_file(Path(__file__).with_name(f)) for f in
            ("retained_series.py", "retained_gaps.py", "retained_rank.py", "sensor_metrics.py")}


def transition_bands(project, config, plan, report):
    """Post hoc partition. Prove reconciliation to every primary phase count before inclusion."""
    project_packages()
    import numpy as np
    import sensor_metrics as sm

    path=project/config["manifest"]
    ensure_unlinked(path)
    require(path.resolve().is_relative_to(project.resolve()) and digest_file(path)==report["manifest"],
            "Use the original matrix manifest within this project")
    limits=config["limits"]
    require(type(limits) is list and 1<=len(limits)<=12
            and all(type(v) is int and 1<=v<12*plan["blocks"]-1 for v in limits)
            and limits==sorted(set(limits)), "Use increasing counts of adjacent changes")
    result={}
    cutoff=plan["cutoffs"][0]
    for entry in report["panels"]:
        base=entry["scores"][0]
        q=base["threshold"]
        tallies=[[] for _ in range(len(limits)+1)]
        changes=0
        for s in report["sources"]:
            if s["panel"]!=entry["name"] or "mae" not in s:continue
            file=path.parent/s["file"]
            ensure_unlinked(file)
            require(file.parent.resolve()==path.parent.resolve() and digest_file(file)==s["matrix_sha256"],
                    "The grid changed before the supplementary analysis")
            x=np.loadtxt(file,dtype=np.int64,delimiter=",",ndmin=2)[:,2:]
            z=x.reshape(len(x),-1,12)
            events=((z.min(2)<q)&(z.max(2)>=q)).any(1)
            transitions=np.count_nonzero(np.diff(x<q,axis=1),axis=1)
            changes+=int(transitions.sum())
            groups=np.searchsorted(limits,transitions)
            truth=(x<q).sum(1)[:,None]
            linear=sm.schedules(z,q,sm.sparse(z,4))
            mean=sm.midpoint(sm.rounded_bounds(z.min(2),z.max(2),(z.sum(2)+6)//12,size=12,cutoff=q))
            errors={"Linear":plan["minutes"]*abs(linear-truth),
                    "Mean":plan["minutes"]*abs(mean.sum(1)[:,None]-truth)}
            for i,rows in enumerate(tallies):
                rows.append(sm.phase_table(errors,events&(groups==i),cutoff))
        full=sm.phase_summary([np.sum(rows,axis=0) for rows in tallies])
        require(changes==entry["transitions"] and all(v==base["phase"][str(cutoff)][k] for k,v in full.items()),
                "Transition bands disagree with the primary comparison")
        result[entry["name"]]=[sm.phase_summary(rows) for rows in tallies]
    return result


def extend(plan, extra):
    """Add a new period with otherwise identical network, site list, grid and screening."""
    source = next((p for p in plan["panels"] if p["name"] == extra["parent"]), None)
    require(source and source["role"] == "external" and extra["period"] not in [p["period"] for p in plan["panels"]]
            and all(len(extra[key].strip()) >= 20 for key in ("learned","decision","limitations"))
            and extra["candidate"] != extra["comparator"]
            and {extra["candidate"],extra["comparator"]} <= {"Scale","Nested","Five","Escape","Mean","Sum","PAA"},
            "Specify a separate period and a preselected comparison after exploration")
    panel = dict(source, name=extra["name"], period=extra["period"])
    combined = dict(plan, panels=[*plan["panels"],panel], temporal=extra)
    validate(combined)
    return combined


def execute(project, command, path, consent, preview):
    folder = project/"journal"
    lock = folder/"sensor-plan.json"
    reserve = folder/"sensor-reserve.json"
    result = folder/"sensor-results.json"
    for f in (lock, reserve, result, path):
        if f is not None:
            ensure_unlinked(f)
    question = read(project/"research.json")["question"]
    if command == "sensor-plan":
        require(not folder.exists() or not any(folder.iterdir()), "Use an empty journal directory")
        plan = read(path)
        validate(plan)
        require(question == plan["question"], "The question differs from the project")
        folder.mkdir(exist_ok=True)
        signed(lock, plan=plan, registered=utc())
    protocol = checked(lock)
    plan = protocol["plan"]
    validate(plan)
    require(question == plan["question"], "The project question changed")
    if command == "sensor-reserve":
        require(not reserve.exists() and not result.exists(), "Freeze the follow-up before scoring the new inputs")
        extra = read(path)
        extend(plan,extra)
        signed(reserve, parent=protocol["sha256"], extra=extra, registered=utc())
    if reserve.exists():
        add = checked(reserve)
        require(add["parent"] == protocol["sha256"], "Follow-up does not match the original plan")
        plan = extend(plan,add["extra"])
        protocol = dict(add,plan=plan)
    state = dict(kind="sensors", article="", requests=0, references=0, records=0, errors=[], author_checks=[],
                 notes=[question], accepted_as_written=False, corrections_verified=False, next_stage="sensor-run",
                 current_code=True, sensor_plan=protocol)
    if command in ("sensor-run", "sensor-check"):
        create = command == "sensor-run"
        require(create != result.exists(), "Use sensor-check for an existing analysis")
        project_packages()
        from sensor_metrics import measure
        report = measure(plan, path)
        if create:
            signed(result, protocol=protocol["sha256"], engine=engine(), report=report, measured=utc())
        require(report == checked(result)["report"], "Input or repeated calculations changed")
        state["notes"].append("관측값, 시작 시각별 오차, 48비트 기록과 표 대조 완료")
    if not result.exists():
        require(command in ("sensor-plan", "sensor-reserve", "verify"), "Run the sensor comparison first")
        return state
    saved = checked(result)
    require(saved["protocol"] == protocol["sha256"], "The analysis belongs to another protocol")
    state.update(sensor_results=saved, current_code=saved["engine"] == engine(), next_stage="sensor-paper")
    state["records"] = sum(p["cases"] for p in saved["report"]["panels"])
    for row in saved["report"]["panels"]:
        state["notes"].append(f"{row['name']} · {row['sites']}곳 · {row['cases']}건 · "
                              f"시각별 순위 역전 {row['reversal']} · 저장량 비교 {row['budget']}")
    if "temporal" in saved["report"]:
        trial = saved["report"]["temporal"]
        state["notes"].append(f"별도 기간 {trial['name']} · {trial['candidate']} 대 {trial['comparator']} · {trial['result']}")
    if command not in ("sensor-run", "sensor-check") or (folder/"transactions.json").exists():
        import journal_transactions
        return journal_transactions.execute(project,command,path,consent,preview,state)
    return state
