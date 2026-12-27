"""Post-assessment stress tests. Analysis is chosen by the design, never by generated code."""
from importlib import import_module
from journal_values import require

REPORTS = dict(linkage="journal_fixed_entry", measurements="journal_nested_risk",
               thresholds="journal_counterexamples", oscillators="journal_yield")


def collect(plan,previous,obs,hashes,request):
    kind = plan["kind"]
    settings = dict(request)
    output = {}
    require(settings.get("analysis") in ("paired","decision"), "Select the paired comparison or decision audit")
    if kind=="linkage":
        from journal_alternative_ranks import collect as assignments
        require({"analysis","files"}<=set(settings)<={"analysis","files","spans","tolerances","rate_counts","agreement"}
                and settings["analysis"]=="paired" and ("spans" not in settings or settings["spans"]),
                "Specify paired analysis, raw inputs and optional increasing selection durations")
        if "tolerances" in settings:
            from journal_robustness import tolerance_counts
            require("spans" in settings, "Vary selection duration before assessing tolerance")
            tolerance_counts([],settings["tolerances"])
        for key in ("rate_counts","agreement"):
            if key in settings:
                require("spans" in settings and settings[key] is True, "Specify a matched outcome audit")
        paths = settings.pop("files")
        output["assignments"] = assignments(plan,previous,obs,paths,hashes,settings.get("spans"))
        if "spans" in settings:
            output["grid"] = [r.pop("grid") for r in output["assignments"]]
    if kind=="measurements":
        from journal_nested_risk import experiments
        output["risks"] = experiments(plan,obs,settings)
    elif kind!="linkage":
        require(set(settings)=={"analysis"}, "Supply the design-led audit request")
    return dict(settings=settings,**output)


def report(plan,previous,obs,spec):
    name = REPORTS[plan["kind"]]
    values = import_module(name).report(plan,previous,obs,spec)
    if "grid" in spec:
        from journal_fixed_entry import agreement_table,grid_tables,rate_table,tolerance_table
        grid = grid_tables(plan,obs,spec)
        settings = spec["settings"]
        if "tolerances" in settings:
            values["supplement"].append(tolerance_table(grid,settings["spans"],settings["tolerances"]))
        if settings.get("agreement"):
            values["supplement"].append(agreement_table(obs))
        if settings.get("rate_counts"):
            values["supplement"].append(rate_table(obs))
        values["supplement"].extend(grid)
    if spec["settings"]["analysis"]=="decision":
        values["supplement"].extend(decisions(plan,obs,spec))
    return values


def decisions(plan,obs,spec):
    """Late checks use recorded measurements, never supplied tables or model-written code."""
    require(plan["kind"] in ("measurements","oscillators"), "Select a budget or screening study")
    return import_module(REPORTS[plan["kind"]]).decisions(plan,obs,spec)
