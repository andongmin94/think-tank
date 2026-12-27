"""Link interpreted results to exact table cells before rendering either manuscript format."""
import re

from journal_values import require

CELL = re.compile(r"\{\{([1-9]\d*),([1-9]\d*)\}\}")
MEASURE = re.compile(r"[-+−]?(?:\d+(?:\.\d+)?|\.\d+)(?:[eE][+-]?\d+)?%?|\d+(?:/\d+)+")


def bind(tables, readings):
    issues, rendered, links = [], [], []
    for n,(item,reading) in enumerate(zip(tables,readings,strict=False),1):
        values = []
        def selected(m,item=item,n=n,values=values):
            row,column = int(m[1]),int(m[2])
            if row>len(item["rows"]) or column>len(item["columns"]):
                issues.append(f"Table {n} has no cell {m[0]}")
                return m[0]
            value = item["rows"][row-1][column-1]
            if not MEASURE.fullmatch(value):
                issues.append(f"Table {n} needs a measured quantity at {m[0]}")
            values.append(dict(row=row,column=column,field=item["columns"][column-1],value=value))
            return value
        line = CELL.sub(selected,reading)
        if "{{" in line or "}}" in line or not values:
            issues.append(f"Link the interpretation of Table {n} to a cell using double braces")
        if re.search(r"(?<![\w.])[-−+]?\d+\.\d+", CELL.sub("",reading)):
            issues.append(f"Use a cell reference for decimal results in Table {n}")
        links.append(dict(table=n,title=item["title"],reading=reading,cells=values))
        rendered.append(line)
    if len(readings)!=len(tables):
        issues.append("Link each main table to one interpretation")
    return rendered,links,issues


def check(tables,links):
    text,actual,issues = bind(tables,[x["reading"] for x in links])
    require(not issues and actual==links and len(text)==len(tables),
            "A result statement no longer refers to its recorded table")
    return sum(len(x["cells"]) for x in links)
