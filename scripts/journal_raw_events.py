"""Rebuild public event tables from the selected raw archives, without a prior study directory."""
from collections import defaultdict
import csv
from datetime import UTC, datetime, timedelta
import gzip
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

import journal_entry
from journal_values import require
import study_replication as rep


def flattened(path, target, first, stop):
    """Map a public flattened GA4 export to the same UTC event columns in a private workspace."""
    rows=[]
    missing={"","<Other>","(not set)","NULL","null"}
    start=int(first.replace(tzinfo=UTC).timestamp())
    end=int(stop.replace(tzinfo=UTC).timestamp())
    with path.open(encoding="utf-8-sig",newline="") as stream:
        records=csv.reader(stream)
        columns=next(records)
        t,e,u,k=[columns.index(key) for key in ("event_timestamp","event_name","user_pseudo_id","ga_session_id")]
        for row in records:
            if row==columns:
                continue
            require(len(row)==len(columns),"Unexpected flattened row width")
            stamp=int(row[t])//1_000_000
            if start<=stamp<end:
                user,key=row[u].strip(),row[k].strip()
                require(not any(c in user+key for c in ',|"\r\n'),"Ambiguous event identifier")
                event={"view_item":"view","purchase":"purchase"}.get(row[e],"other")
                rows.append((stamp,event,"" if user in missing else user,"" if key in missing else key))
    rows.sort()
    with gzip.open(target,"xt",encoding="utf8",newline="",compresslevel=1) as out:
        out.write("event_time,event_type,user_id,user_session\n")
        last=None
        for stamp,event,user,key in rows:
            if stamp!=last:
                last=stamp
                at=datetime.fromtimestamp(stamp,UTC).strftime("%Y-%m-%d %H:%M:%S UTC")
            out.write(f"{at},{event},{user},{key}\n")


def first_day(path):
    opener=gzip.open if path.suffix==".gz" else open
    with opener(path,"rb") as stream:
        header=next(stream)
        if b"event_timestamp" in header and b"ga_session_id" in header:
            return None
        require(header.startswith(b"event_time,event_type,"),"Unrecognized event columns")
        return datetime.fromisoformat(next(stream)[:10].decode("ascii"))


def reproduce(s1,folder,files):
    with TemporaryDirectory(prefix="journal-utc-") as temporary:
        return recount(s1,folder,files,Path(temporary))


def recount(s1,folder,files,temporary):
    values=s1["observations"]
    samples=values["samples"]
    cohorts=values["cohorts"]
    archives=s1["archives"]
    require(len(archives)==len(files) and {a["sha256"] for a in archives}==set(files),
            "Select each public archive exactly once")
    by_source=defaultdict(list)
    for item in archives:
        name=files[item["sha256"]]
        by_source[item["source"]].append((first_day(rep.resolve_source(folder,name)),name))
    require(set(by_source)=={s["name"] for s in samples},"Unexpected comparison source")
    starts={}
    normalized={}
    original=set()
    subsequent=set()
    pre_entry=set()
    cuts={s["boundaries"][0] for s in samples if s["period"]=="Internal"}
    require(len(cuts)<=1,"Use a single internal entry boundary")
    cutoff=datetime.fromisoformat(cuts.pop()) if cuts else None
    selected={}
    prior_ids=set()
    used=set()
    for panel in samples:
        label,period=panel["name"],panel["period"]
        begin,_,end=map(datetime.fromisoformat,panel["boundaries"])
        stop=end+timedelta(days=max(panel["days"]))
        group=by_source[label]
        mapped=any(day is None for day,_ in group)
        if mapped:
            require(len(group)==1 and period in ("Earlier","Exploratory"),
                    "Use one flattened export for the earlier comparison")
            names=[group[0][1]]
        else:
            names=[n for day,n in sorted(group) if day<stop and (day>=begin or period=="Holdout")]
        require(names and (label,period) not in selected,"Missing or repeated event sample")
        selected[label,period]=names
        used.update(names)
        print(f"Rebuilding {label} ({period})",file=sys.stderr,flush=True)
        rule=dict(boundaries=panel["boundaries"],gap_minutes=panel["minutes"])
        data=dict(view=cohorts["view"],purchase=cohorts["outcome"],thresholds=[cohorts["threshold"]],days=panel["days"])
        collect=defaultdict(list)
        options={}
        if period=="Original":
            excluded=set()
            for day,n in group:
                if n in names:
                    collect[n].append(original)
                    if cutoff and day<cutoff:
                        collect[n].append(pre_entry)
        elif period in ("Later","Secondary"):
            excluded=original
            for n in names:
                collect[n].append(subsequent)
        elif period=="Internal":
            excluded=pre_entry
        elif period in ("Earlier","Exploratory","Holdout","Further"):
            original.update(subsequent)
            subsequent.clear()
            excluded=original
            if period=="Holdout":
                candidates=set()
                for name in names:
                    candidates.update(rep.source_ids(rep.resolve_source(folder,name),dict(design="events")))
                excluded=original.intersection(candidates)
                require(len(excluded)==values["matches"],"Different overlap with earlier data")
                del candidates
                options["prefix"]=set()
            elif period=="Earlier":
                options["starts"]=starts
            elif period=="Exploratory":
                require(starts,"Missing earlier entry times for pooling")
                options.update(starts=starts,across=True)
                excluded=set()
        else:
            raise ValueError("Unrecognized cohort design")
        location=folder
        input_names=names
        if mapped:
            location=temporary
            if label not in normalized:
                output=location/f"{len(normalized)}.csv.gz"
                flattened(folder/names[0],output,begin,stop+timedelta(days=1))
                normalized[label]=(output.name,begin,stop)
            filename,start,limit=normalized[label]
            require((start,limit)==(begin,stop),"Pooled comparison changed its calendar")
            input_names=[filename]
        if period in ("Earlier","Further"):
            for n in input_names:
                collect[n].append(prior_ids)
        obs=rep.event_sample(location,dict(files=input_names,label=label),data,rule,excluded,
                             count_gaps=True,collect=collect,**options)
        require(obs["gaps"]==panel["gaps"] and sorted(obs["pairs"])==sorted(panel["pairs"]),
                f"Raw paired table differs for {label} ({period})")
        if period=="Holdout":
            require((obs["prior"],obs["excluded"])==(values["prior"],values["rejected"]),
                    "Different pre-entry exclusions")
        if period in ("Earlier","Further"):
            original.update(prior_ids)
            prior_ids.clear()
    require(used==set(files.values()),"Unassigned event file")
    counts=dict(primary_samples=len(samples))
    if extra:=s1.get("followup"):
        expected=[]
        observed=[]
        for spec in extra["settings"]:
            names=selected[spec["name"],spec["period"]]
            require(spec["file_count"]==len(names),"Different entry selection inputs")
            expected.extend(names)
            print("Checking earliest selection",spec["name"],file=sys.stderr,flush=True)
            observed.append(journal_entry.scan(folder,dict(spec,files=names),journal_entry.panel(spec,values),cohorts))
        require(expected==[files[h] for h in extra["inputs"]] and observed==extra["observations"],
                "Raw entry comparisons differ")
        counts["additional_samples"]=len(observed)
    return counts
