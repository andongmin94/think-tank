"""Turn a set of matched score matrices into two paired selection policies for journal.py."""
import argparse
import csv
from fractions import Fraction
import io
import json
from pathlib import Path
import sys

from _publication_files import digest_file, ensure_unlinked
from events import read
from journal_values import number, require, table
from study_replication import resolve_source


def matrix(path):
    with path.open(encoding="utf-8-sig",newline="") as stream:
        rows=csv.reader(stream,strict=True)
        columns=next(rows)[1:]
        require(len(columns)>=3 and len(set(columns))==len(columns) and all(columns),"Need distinct repeat labels")
        values={}
        for name,*scores in rows:
            require(name and name not in values and len(scores)==len(columns),"Repeated unit or missing repeat")
            parsed=tuple(map(Fraction,scores))
            require(all(0<=x<=1 for x in parsed),"Scores must be proportions")
            values[name]=parsed
    require(values,"Empty score file")
    return columns,values


def average(values):
    return sum(values,Fraction())/len(values)


def winners(column):
    best=max(column)
    return [i for i,x in enumerate(column) if x==best]


def policies(scores):
    """A row is an alternative, a column a repeat. Maximize the expected score over exact ties."""
    columns=list(zip(*scores,strict=True))
    count=len(columns)
    require(count>=2,"Need a distinct scoring repeat")
    totals=[sum(row) for row in scores]
    choices=[winners(c) for c in columns]
    scores_a=[]
    scores_b=[]
    pooled=[]
    for j,test in enumerate(columns):
        others=[average([test[i] for i in choice]) for k,choice in enumerate(choices) if k!=j]
        scores_a.append(average(others))
        chosen=winners([total-x for total,x in zip(totals,test,strict=True)])
        pooled.append(chosen)
        scores_b.append(average([test[i] for i in chosen]))
    # Transpose the single-repeat comparison and check the second rule by explicitly deleting each column.
    alternate=average([average([average(row[:j]+row[j+1:]) for i,row in enumerate(scores) if i in best])
                       for j,best in enumerate(choices)])
    require(alternate==average(scores_a),"Single-repeat scores do not reconcile")
    reference=winners(totals)
    full=max(totals)
    loss=[[],[],[],[]]
    for j,chosen in enumerate(pooled):
        require(chosen==winners([sum(row[:j]+row[j+1:]) for row in scores]),"Included a held-out score")
        base=average([columns[j][i] for i in reference])
        single=choices[j]
        loss[0].append((full-average([totals[i] for i in single]))/(count-1))
        loss[1].append((max(columns[j])-base)/(count-1))
        loss[2].append(full-average([totals[i] for i in chosen]))
        loss[3].append(average([totals[i]-columns[j][i] for i in chosen])-(full-base))
        require(all(part[-1]>=0 for part in loss) and loss[2][-1]+loss[3][-1]==base-scores_b[j],
                "Selection loss does not reconcile for the held-out column")
    single_deficit,single_edge,pool_deficit,pool_edge=map(average,loss)
    require(single_deficit+single_edge==Fraction(full,count)-average(scores_a) and
            pool_deficit+pool_edge==Fraction(full,count)-average(scores_b),"Mean selection losses differ")
    return scores_a,scores_b,dict(tied_single=sum(len(c)>1 for c in choices),
                                  tied_pool=sum(len(c)>1 for c in pooled),oracle=Fraction(full,count),
                                  single_deficit=single_deficit,single_edge=single_edge,
                                  pool_deficit=pool_deficit,pool_edge=pool_edge,
                                  stable=len(set(map(tuple,pooled)))==1)


def split(path,columns,matrices):
    with path.open(encoding="utf-8-sig",newline="") as f:
        rows=csv.reader(f,strict=True)
        header=next(rows)
        require(len(set(columns))==len(matrices) and all(header.count(k)==1 for k in columns),
                "Check the published comparison columns")
        selected=set()
        for row in rows:
            name=row[0]
            require(name and name not in selected,"Repeated additional unit")
            selected.add(name)
            for field,scores in zip(columns,matrices,strict=True):
                require(name in scores and abs(average(scores[name])-Fraction(row[header.index(field)]))<=Fraction(1,10**6),
                        "Published row mean differs. Reconcile the corrected archive before proceeding.")
    return selected


def derive(root,plan,panel):
    files=plan["scores"]
    require(len(files)>=2 and len({x["label"] for x in files})==len(files),"Need distinct candidates")
    selected=[resolve_source(root,x["file"]) for x in files]
    published=resolve_source(root,plan["membership"])
    hashes=[digest_file(p) for p in [*selected,published]]
    require(len(set(hashes))==len(hashes),"Duplicate score inputs")
    labels,tables=zip(*(matrix(p) for p in selected),strict=True)
    require(all(row==labels[0] for row in labels) and all(t.keys()==tables[0].keys() for t in tables),
            "Match every task and repeated score column before selection")
    more=split(published,[x["published"] for x in files],tables)
    names=more if panel=="additional" else set(tables[0])-more
    require(len(names)>=2,"At least two eligible units required")
    anchor=[x["label"] for x in files].index(plan["fixed"])
    omit=labels[0].index(plan["omit"])
    out=io.StringIO(newline="")
    wr=csv.writer(out,lineterminator="\n")
    wr.writerow(["task","policy","accuracy"])
    rows=[]
    for name in sorted(names):
        scores=[t[name] for t in tables]
        a,b,more_checks=policies(scores)
        short_a,short_b,_=policies([s[:omit]+s[omit+1:] for s in scores])
        for group,values in zip(("Single","Pooled"),(a,b),strict=True):
            for value in values:
                wr.writerow([name,group,format(float(100*value),".17g")])
        rows.append(dict(single=average(a),pooled=average(b),fixed=average(scores[anchor]),
                         change=average(b)-average(a),without=average(short_b)-average(short_a),**more_checks))
    fields=("single","pooled","fixed","oracle","change","without","single_deficit","single_edge",
            "pool_deficit","pool_edge")
    means={k:float(100*average([r[k] for r in rows])) for k in fields}
    counts={k:sum(r[k] for r in rows) for k in ("stable","tied_single","tied_pool")}
    counts.update(wins=sum(r["change"]>0 for r in rows),ties=sum(r["change"]==0 for r in rows),
                  losses=sum(r["change"]<0 for r in rows))
    require(hashes==[digest_file(p) for p in [*selected,published]],"Changing score inputs")
    return out.getvalue().encode("utf8"),dict(units=len(names),repeats=len(labels[0]),candidates=len(files),
                                              counts=counts,means=means,source_hashes=hashes)


def run(config,panel,output,*,verify=False):
    ensure_unlinked(config)
    ensure_unlinked(output)
    raw,summary=derive(config.parent,read(config),panel)
    if verify:
        require(output.read_bytes()==raw,"Paired input does not match the score matrices")
    else:
        with output.open("xb") as target:
            target.write(raw)
    return summary


def definition(plan,summary):
    """Public column identities and checks, without paths or task-level performance."""
    counts,means=summary["counts"],summary["means"]
    rows=[["Selection protocol","Fixed comparator "+plan["fixed"]+". Omit column "+plan["omit"]+" in sensitivity.",
           "Maximize a proportion. Split ties uniformly over exact decimal maxima. Evaluate both rules on the same excluded column."]]
    for method,checksum in zip(plan["scores"],summary["source_hashes"][:-1],strict=True):
        rows.append(["Candidate "+method["label"],"Published column "+method["published"],checksum])
    rows.append(["Published means","Panel membership and comparison to within-row means, absolute tolerance 0.000001.",
                 summary["source_hashes"][-1]])
    rows.append(["Initial panel checks",f"{summary['units']} tasks, {summary['repeats']} repeats, {summary['candidates']} candidates.",
                 f"Mean percent correct for the fixed comparator {means['fixed']:.4f}. "
                 f"Average of task-specific best full-row means {means['oracle']:.4f}. "
                 f"Pooled minus single without the designated column {means['without']:.4f} percentage points."])
    rows.append(["Initial selections","Count each choice column once per task for Single, and each omitted column once per task for Pooled.",
                 f"Tied maxima in {counts['tied_single']} single and {counts['tied_pool']} pooled selections. "
                 f"The pooled maximizing set was invariant to the omitted column in {counts['stable']} tasks. "
                 f"Positive, zero and negative changes in {counts['wins']}, {counts['ties']} and {counts['losses']} tasks."])
    return rows


def source_files(folder,name):
    plan=read(resolve_source(folder,name))
    names=[name,plan["membership"],*[x["file"] for x in plan["scores"]]]
    require(len(set(names))==len(names),"Use a separate file per candidate")
    return {n:digest_file(resolve_source(folder,n)) for n in names}


def paired_checks(folder,name,original,additional):
    require(original["design"]=="paired" and original["data"]["groups"]==["Single","Pooled"],
            "Use paired Single and Pooled results")
    result={}
    for panel,sources in (("original",original["data"]["sources"]),("additional",additional)):
        require(len(sources)==1 and len(sources[0]["files"])==1,"Use one paired score file per panel")
        path=resolve_source(folder,sources[0]["files"][0])
        result[panel]=run(resolve_source(folder,name),panel,path,verify=True)
    require(result["original"]["source_hashes"]==result["additional"]["source_hashes"],"Matrices changed")
    return result


def loss_table(checks):
    rows=[]
    for panel in ("original","additional"):
        data=checks[panel]["means"]
        for group,key in (("single","single"),("pooled","pool")):
            values=[data["oracle"],data["oracle"]-data[group],data[key+"_deficit"],data[key+"_edge"]]
            rows.append([panel.capitalize(),group.capitalize(),*[number(x) for x in values]])
    return table("Mean losses from the best full-row score",["Panel","Rule","Best","Loss","Deficit","Edge"],
                 rows,"Best is a mean percentage. Loss in percentage points equals Deficit plus Edge "
                 "before rounding. Both terms are nonnegative. The reference uses all scores.")


def controls(checks):
    rows=[]
    for panel in ("original","additional"):
        item=checks[panel]
        c=item["counts"]
        rows.append([panel.capitalize(),number(item["means"]["fixed"]),number(item["means"]["without"]),
                     c["tied_single"],c["tied_pool"],c["stable"],c["wins"],c["ties"],c["losses"]])
    return table("Checks on both score panels",
                 ["Panel","Fixed","Without","Single ties","Pooled ties","Stable","Positive","Zero","Negative"],
                 rows,"Fixed uses the fixed comparator without selection. Without is the paired change in percentage "
                 "points after dropping the designated column. Stable counts tasks whose pooled maximizing "
                 "set did not change with the omitted column. The last three columns count paired task differences.")


BOUNDS=[
    "After examining the initial comparison, we decomposed each rule's shortfall from the highest "
    "candidate mean over all columns. This is an algebraic diagnostic, not a further prediction. "
    "Within a task let F denote a candidate with the largest sum over all columns. For any candidate, "
    "its deficit is the sum for F minus its own sum. Average all quantities uniformly over tied choices.",
    "For Pooled, the score of F on the omitted column minus that of the selected candidate equals "
    "the selected candidate's deficit plus its advantage over F in summed score on the remaining "
    "columns. Both terms are nonnegative by the two maximizations. For Single, fix the selection "
    "column instead. The loss summed over all other columns equals the winner's deficit plus its "
    "advantage over F on the selection column. Divide both terms by the number of remaining columns. "
    "We call these advantages, with the corresponding normalization, the edge.",
    "Averaging over columns proves that the best full-row mean bounds both rule means from above "
    "on every task. Neither rule is necessarily better than the other. We verified the identities "
    "with exact arithmetic before summarizing across tasks. The bound is specific to these rules."
]


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("plan",type=Path)
    parser.add_argument("panel",choices=["original","additional"])
    parser.add_argument("output",type=Path)
    parser.add_argument("--verify",action="store_true")
    args=parser.parse_args()
    try:
        print(json.dumps(run(args.plan,args.panel,args.output,verify=args.verify),allow_nan=False))
    except (ValueError,OSError,IndexError,TypeError,KeyError,csv.Error,ArithmeticError,StopIteration) as exc:
        sys.exit("Score comparison stopped. "+str(exc))
