"""Plan-driven checks for screening, policy loss, repeated choice and observation opportunity."""
from importlib import import_module
from journal_values import require

REPORTS = dict(thresholds="journal_downside", measurements="journal_repeated_cost",
               oscillators="journal_coupled_errors", linkage="journal_opportunity_report")


def chart(table_index, data, rows, series, label, caption):
    """Bind every plotted point to a named cell. Formatting cannot supply extra measurements."""
    require(type(table_index) is int and table_index>0 and len(series)==2
            and len({col for _,col in series})==2
            and all(type(col) is int and 0<=col<len(data["columns"]) for _,col in series),
            "Choose two distinct series within the measurement table")
    points = []
    for title,index in rows:
        require(type(index) is int and 0<=index<len(data["rows"]), "Missing chart row")
        values = [float(data["rows"][index][col]) for _,col in series]
        require(all(abs(v)<float("inf") for v in values), "Select finite, observed values for the figure")
        points.append(dict(label=title,row=index,values=values))
    require(points and len({x["row"] for x in points})==len(points),
            "Give every displayed comparison its own observation")
    return dict(table=table_index,source=data["title"],points=points,series=[list(t) for t in series],
                axis=label,caption=caption)


def extend(result,plan,previous,observations):
    import journal_after
    kind = plan["kind"]
    extra, cfg = plan["challenge"],plan["config"]
    if kind=="measurements":
        retained = journal_after.budgets(cfg,observations,extra["families"])
    elif kind=="oscillators":
        retained = journal_after.magnitudes(cfg,observations)
    elif kind=="linkage":
        from journal_variants import report
        retained = report(cfg,previous,observations,observations["ranks"])
    else:
        retained = {}
    extension = import_module(REPORTS[kind]).report(cfg,extra,observations,previous)
    for field in ("checks","audit","methods","results"):
        result[field].extend(retained.get(field,[]))
        result[field].extend(extension[field])
    result["supplement"] = [*result["tables"], *result["supplement"], *retained.get("tables",[]),
                            *retained.get("supplement",[]), *extension["supplement"]]
    for field in ("tables","criterion_met","abstract","figure","diagnostic"):
        result[field] = extension[field]
    result["audit"].append("기존 표와 추가 비교를 S1에서 확인할 수 있습니다. 그림의 모든 점은 본문 표의 값과 연결됩니다.")
    return result
