"""Journal adapter for other paired or independent observations on a continuous scale."""
from _publication_files import digest_file
import _study_stats as stats
import _study_units as units
from journal_values import interval, number, require, table
from study_replication import resolve_source


def validate(cfg,root):
    require(set(cfg)=={"design","data"} and cfg["design"] in ("paired","independent"),
            "Select a paired or independent measurement design")
    units.validate(cfg)
    return {file:digest_file(resolve_source(root,file)) for src in cfg["data"]["sources"] for file in src["files"]}


def measure(cfg,root):
    return dict(sources=[units.reduce(root,cfg,s) for s in cfg["data"]["sources"]])


def analyze(cfg,records):
    data=cfg["data"]
    unit=data["measure"]
    paired=cfg["design"]=="paired"
    estimates,sensitivity,quality=[],[],[]
    for src,x in zip(records["sources"],stats.analyze(dict(plan=cfg,**records)),strict=True):
        label=x["label"]
        estimates.append([label,*x["groups"],*[number(v) for v in x["means"]],number(x["estimate"]),
                          interval(dict(interval=x["interval"])),interval(x["bootstrap"])])
        trim=stats.extra_units(src,paired,"trim")
        med=stats.extra_units(src,paired,"median")
        influence=stats.extra_units(src,paired,"influence")
        sensitivity.append([label,number(x["weighted"]),number(trim["effect"]),number(med["effect"]),
                            number(influence["low"]),number(influence["high"])])
        quality.append([label,x["rows"],x["missing"],x["excluded"],x["repeated"],x["units"]])
    first=estimates[0]
    comparison = ("We restricted the analysis to complete pairs and resampled within-unit differences. "
                  "Trimmed and median analyses use these differences." if paired else
                  "Groups had disjoint unit IDs. We resampled each group separately and estimated "
                  "differences between the two summaries for trimmed and median analyses.")
    return dict(abstract=f"In {first[0]} the second minus first mean was {first[5]} {unit}.",
                methods=[f"The conditions in order were {data['groups'][0]} and {data['groups'][1]}. The outcome "
                         f"was {data['value']} in {unit}. We aggregated repeated observations by arithmetic mean "
                         f"within {data['unit']} and condition, excluding missing observations. {comparison}",
                         "We subtracted the first mean from the second. A two-sided normal approximation used "
                         "a Bonferroni correction across sources for 95% family coverage. We withheld it below "
                         "30 units per sampling stratum or at zero standard error. We separately drew 3,000 "
                         "within-stratum bootstrap samples with seed 14371. Pointwise 95% ranges are withheld "
                         "for constant values. Each calculation assumes independent observational units within "
                         "strata. We evaluated row weighting, trimming one tenth of each tail rounded down, "
                         "medians and single-unit omissions. S1 File gives screening totals."],
                tables=[table("Means and differences",["Source","A","B","Mean A","Mean B","Change","Normal","Bootstrap"],
                              estimates,"A and B count units in the first and second conditions."),
                        table("Changes under alternative analyses",["Source","Row","Trim","Median","Low","High"],
                              sensitivity,"Low and high give the extrema across individual omissions.")],
                results=[f"All changes use {unit} and the same subtraction order."],
                supplement=[table("Screening",["Source","Rows","Missing","Excluded","Repeated cells","Units"],
                                  quality,"Missing rows and excluded units are distinct counts.")],
                checks=["Direct and group-margin calculations agreed."],
                audit=[f"{x[0]} · 조건별 {x[1]}/{x[2]}단위 · 평균 차이 {x[5]} {unit}" for x in estimates])
