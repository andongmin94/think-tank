"""Show changes to scientific notation and citations between two local manuscripts.

Compare two UTF-8 files, or read {"original": "...", "edited": "..."} on stdin.
This is a textual comparison, not validation of claims or semantic equivalence.
No manuscript is modified and no external service is contacted.
"""

import argparse
from difflib import SequenceMatcher
from itertools import zip_longest
import json
from pathlib import Path
import re
import sys

UNIT = r"(?:°[CF]|K|min|mol|h|[TGMkcmμµunp]?(?:eV|Hz|Pa|W|J|N|s|g|m|L|A|V|B))(?![A-Za-z])"
RELATION = r"(?:[<>!=]=|[=<>≤≥≈≠≲≳])"
SIGNALS = re.compile(
    r"(?P<table>^[ \t]*\|[^\n]*\|[ \t]*$)"
    r"|(?P<formula>(?<!\\)\$\$(?s:.*?)\$\$|(?<!\\)\$(?:\\[^\n]|[^\\$\n])+\$"
    r"|\\\((?s:.*?)\\\)|\\\[(?s:.*?)\\\]"
    r"|\\begin\{(?P<env>(?:equation|align|gather|multline)\*?)\}(?s:.*?)\\end\{(?P=env)\})"
    r"|(?P<citation>\[(?:[Ss]?\d+(?:\s*[,;–-]\s*[Ss]?\d+)*|-?@[^\]\n]+|\^[^\]\n]+)\]"
    r"|\\(?:cite[pt]?|autocite|parencite|ref|eqref)\*?(?:\[[^\]\n]*\]){0,2}\{[^}\n]+\})"
    r"|(?P<link>https?://[^\s<>\]]+|10\.\d{4,9}/[^\s<>\]]+)"
    r"|(?P<operator>(?<=\d)[ \t]*[+−×÷±*/:^~-](?=[ \t]*\d)"
    rf"|{RELATION}(?=[ \t]*[+−-]?(?:\d|\.\d))|(?<=\d)[ \t]*{RELATION}(?=[ \t]*[A-Za-zΑ-ω]))"
    r"|(?P<number>[+−-]?(?:(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?|\.\d+)(?:[eE][+−-]?\d+)?"
    rf"(?:[ \t]*(?:[%‰]|{UNIT}(?:[ \t]*[·/][ \t]*{UNIT})*))?"
    r"(?:[ \t]*(?:미만|이상|이하|초과))?|[⁺⁻⁰¹²³⁴⁵⁶⁷⁸⁹₀-₉]+)",
    re.MULTILINE,
)
LIMIT = 100


def _table_edges(text):
    """Treat whole rows alike with or without optional Markdown edge pipes."""
    if "|" not in text:
        return text
    rows = text.split("\n")
    end = 0
    for i, row in enumerate(rows):
        if i <= end or "|" not in row or "|" not in rows[i - 1]:
            continue
        divider = row.strip().strip("|").split("|")
        if not all(re.fullmatch(r":?-+:?", cell.strip()) for cell in divider):
            continue
        for j in range(i - 1, len(rows)):
            if "|" not in rows[j]:
                break
            rows[j] = "|" + rows[j].strip().removeprefix("|").removesuffix("|") + "|"
            end = j
    return "\n".join(rows)


def _markers(text):
    if not isinstance(text, str) or "\0" in text:
        raise ValueError("UTF-8 텍스트 원고가 필요합니다.")
    text = text.removeprefix("\ufeff").replace("\r\n", "\n").replace("\r", "\n")
    signals, lines = [], []
    last, line = 0, 1
    text = _table_edges(text)
    for match in SIGNALS.finditer(text):
        line += text.count("\n", last, match.start())
        last = match.start()
        kind, token = match.lastgroup, match.group()
        if kind == "table":
            if not token.strip("|: \t-"):
                continue
            token = " | ".join(part.strip() for part in token.strip()[1:-1].split("|"))
        if kind == "link":
            token = token.rstrip(".,;:)")
        if kind in ("operator", "number"):
            token = "".join(token.split())
        signals.append((kind, token))
        lines.append(line)
    return signals, lines


def _excerpt(item, counterpart):
    if item is None:
        return None
    value = item[1]
    if len(value) <= 160:
        return value
    # Center a long table excerpt on the first actual difference.
    offset = 0
    if counterpart:
        for a, b in zip(value, counterpart[1], strict=False):
            if a != b:
                break
            offset += 1
    start = min(max(0, offset - 60), len(value) - 160)
    return ("…" if start else "") + value[start:start + 160] + ("…" if start + 160 < len(value) else "")


def compare(original, edited):
    before, old_lines = _markers(original)
    after, new_lines = _markers(edited)
    changes = []
    total = 0
    # Repeated zeroes or one source cited hundreds of times can be dropped as
    # alignment anchors by SequenceMatcher. Don't report their unchanged tail.
    start, left, right = 0, len(before), len(after)
    while start < min(left, right) and before[start] == after[start]:
        start += 1
    while min(left, right) > start and before[left-1] == after[right-1]:
        left -= 1
        right -= 1
    diff = SequenceMatcher(None, before[start:left], after[start:right])
    for tag, a, b, c, d in diff.get_opcodes():
        if tag == "equal":
            continue
        for i, j in zip_longest(range(start + a, start + b), range(start + c, start + d)):
            old = before[i] if i is not None else None
            new = after[j] if j is not None else None
            if old == new:
                continue
            total += 1
            if len(changes) == LIMIT:
                continue
            changes.append({"kind": (new or old)[0], "old": _excerpt(old, new), "new": _excerpt(new, old),
                            "old_line": old_lines[i] if old else None, "new_line": new_lines[j] if new else None})
    return {"original_marks": len(before), "edited_marks": len(after), "total": total, "changes": changes}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("original", type=Path, nargs="?")
    parser.add_argument("edited", type=Path, nargs="?")
    parser.add_argument("--stdin", action="store_true", help="Read the two texts as one JSON object")
    args = parser.parse_args(argv)
    if args.stdin and (args.original or args.edited) or not args.stdin and not (args.original and args.edited):
        parser.error("두 파일 또는 --stdin 중 하나를 선택하세요.")
    try:
        if args.stdin:
            pair = json.load(sys.stdin)
            result = compare(pair["original"], pair["edited"])
        else:
            result = compare(args.original.read_text(encoding="utf-8"), args.edited.read_text(encoding="utf-8"))
    except (OSError, ValueError, KeyError, TypeError) as exc:
        print(json.dumps({"error": str(exc)}), file=sys.stderr)
        return 2
    print(json.dumps(result))
    return 0


if __name__ == "__main__":
    sys.exit(main())
