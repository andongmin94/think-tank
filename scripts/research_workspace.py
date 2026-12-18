"""Optional portable research notes, exact evidence links, and manuscript diffs.

No research is executed and no scientific judgment or historical count is inferred.
All write commands require a new directory and leave existing inputs unchanged.
"""

import argparse
import bisect
from datetime import datetime, timezone
import difflib
import hashlib
import json
from pathlib import Path, PurePosixPath
import re
import sys

from _publication_files import digest_file, ensure_unlinked

KINDS = {"source_declared", "observed_static", "derived", "proposed", "measured", "author_stated"}



def _rechecked(entry: dict) -> list:
    """The earlier ids an entry rechecks: one id, or a list when one rewritten sentence answers several findings."""
    named = entry.get("rechecks")
    return [named] if isinstance(named, str) else [n for n in named if isinstance(n, str)] if isinstance(named, list) else []


def _absolute(path: Path) -> Path:
    if not path.is_absolute():
        raise ValueError("Use absolute input and output paths")
    ensure_unlinked(path)
    return path.resolve()


def _json(path: Path) -> dict:
    return _json_snapshot(path)[0]


def _json_snapshot(path: Path) -> tuple[dict, str]:
    path = _absolute(path)
    with path.open("rb") as stream:
        snapshot = stream.read(2 * 1024 * 1024 + 1)
    if len(snapshot) > 2 * 1024 * 1024:
        raise ValueError("Research note JSON must be at most 2 MiB")
    value = json.loads(snapshot.decode("utf-8-sig"))
    if not isinstance(value, dict):
        raise ValueError("Research note input must be a JSON object")
    return value, hashlib.sha256(snapshot).hexdigest()


def _relative(root: Path, name: object) -> Path:
    if not isinstance(name, str) or not name or "\\" in name or ":" in name:
        raise ValueError("Material paths must be portable relative paths using forward slashes")
    parts = PurePosixPath(name)
    if parts.is_absolute() or any(part in {".", "..", ""} for part in name.split("/")):
        raise ValueError("Material paths must remain below their declared root")
    target = root.joinpath(*parts.parts)
    ensure_unlinked(target)
    if not target.resolve().is_relative_to(root):
        raise ValueError("Material path escapes its root")
    return target


def _new_folder(path: Path, *, outside: Path | None = None) -> Path:
    path = _absolute(path)
    if outside is not None and (path.is_relative_to(outside) or outside.is_relative_to(path)):
        raise ValueError("Checkpoint output and source root must be separate trees")
    path.mkdir(parents=True, exist_ok=False)
    return path


def _write(path: Path, value: dict) -> None:
    with path.open("x", encoding="utf-8", newline="\n") as stream:
        stream.write(json.dumps(value, ensure_ascii=False, indent=2) + "\n")


def _manifest(folder: Path) -> None:
    _write(folder / "manifest.json", {"algorithm": "SHA-256", "scope": "Files below this directory; excludes manifest.json. No authenticity or scientific validation is implied.",
           "files": [{"path": p.relative_to(folder).as_posix(), "bytes": p.stat().st_size,
                      "sha256": digest_file(p)} for p in sorted(folder.rglob("*")) if p.is_file()]})


def checkpoint(root: Path, state_path: Path, output_dir: Path) -> dict:
    """Copy explicitly selected materials and supplied notes into a portable tree."""
    root = _absolute(root)
    if not root.is_dir():
        raise ValueError("Material root must be a directory")
    state = _json(state_path)
    required = {"project", "question", "decisions", "next_steps", "constraints", "historical_counts", "files"}
    if set(state) != required or any(not isinstance(state[k], str) for k in ("project", "question")):
        raise ValueError("State requires project, question, decisions, next_steps, constraints, historical_counts and files")
    for key in ("decisions", "next_steps", "constraints", "files"):
        if not isinstance(state[key], list) or any(not isinstance(x, str) for x in state[key]):
            raise ValueError(f"{key} must be a list of strings")
    if not isinstance(state["historical_counts"], dict):
        raise ValueError("historical_counts must retain an explicit object of supplied records")
    names = state["files"]
    if len({name.casefold() for name in names}) != len(names):
        raise ValueError("Selected material paths must be distinct")
    sources = [(name, _relative(root, name)) for name in names]
    if any(not path.is_file() for _, path in sources):
        raise ValueError("Every selected material must be an existing regular file")
    folder = _new_folder(output_dir, outside=root)
    rows = []
    for name, source in sources:
        before = digest_file(source)
        target = folder / "materials" / name
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open("xb") as stream:
            stream.write(source.read_bytes())
        if digest_file(source) != before or digest_file(target) != before:
            raise ValueError("A selected material changed while creating the checkpoint")
        rows.append({"path": "materials/" + name, "original_relative_path": name,
                     "bytes": target.stat().st_size, "sha256": before})
    record = {"format_version": 1, "created_at": datetime.now(timezone.utc).isoformat(),
              "project": state["project"], "question": state["question"],
              "decisions": state["decisions"], "next_steps": state["next_steps"],
              "constraints": state["constraints"], "historical_counts": state["historical_counts"],
              "historical_count_scope": "Supplied historical values retained verbatim; not recalculated or an execution budget.",
              "materials": rows}
    _write(folder / "checkpoint.json", record)
    prose = ["# Research continuation", "", state["project"], "", state["question"]]
    for key in ("decisions", "next_steps", "constraints"):
        prose += ["", "## " + key.replace("_", " ").title(), ""] + ["- " + x for x in state[key]]
    prose += ["", "## Captured materials", ""] + [f"- {item['path']} — SHA-256 `{item['sha256']}`" for item in rows]
    prose += ["", "Historical counts are supplied records, not new measurements. Run resume to check the copied file hashes before continuing.", ""]
    with (folder / "resume.md").open("x", encoding="utf-8", newline="\n") as stream:
        stream.write("\n".join(prose))
    _manifest(folder)
    return {"checkpoint": str(folder), "material_count": len(rows), "existing_inputs_modified": False}


def resume(folder: Path) -> dict:
    """Verify a moved checkpoint without locating the original PC or rewriting it."""
    folder = _absolute(folder)
    manifest = _json(folder / "manifest.json")
    record = _json(folder / "checkpoint.json")
    rows = manifest.get("files")
    if not isinstance(rows, list):
        raise ValueError("Checkpoint manifest requires a file list")
    issues, listed = [], set()
    for item in rows:
        if not isinstance(item, dict) or not {"path", "bytes", "sha256"} <= item.keys():
            raise ValueError("Malformed checkpoint manifest entry")
        path = _relative(folder, item["path"])
        if item["path"].casefold() in listed:
            raise ValueError("Duplicate checkpoint manifest entry")
        listed.add(item["path"].casefold())
        if not path.is_file():
            issues.append({"path": item["path"], "status": "missing"})
        elif path.stat().st_size != item["bytes"] or digest_file(path) != item["sha256"]:
            issues.append({"path": item["path"], "status": "changed"})
    if "checkpoint.json" not in listed or "resume.md" not in listed:
        raise ValueError("Checkpoint notes are absent from its manifest")
    expected = {item["path"]: item for item in rows}
    for path in folder.rglob("*"):
        ensure_unlinked(path)
        if path.is_file():
            name = path.relative_to(folder).as_posix()
            if name != "manifest.json" and name not in expected:
                issues.append({"path": name, "status": "unlisted"})
    materials = record.get("materials")
    if not isinstance(materials, list):
        raise ValueError("Checkpoint requires retained material records")
    for item in materials:
        if not isinstance(item, dict) or not {"path", "bytes", "sha256"} <= item.keys():
            raise ValueError("Malformed retained material record")
        _relative(folder, item["path"])
        bound = expected.get(item["path"])
        if bound is None or any(bound[key] != item[key] for key in ("bytes", "sha256")):
            issues.append({"path": item["path"], "status": "unbound_material"})
    return {"verified": not issues, "issues": issues, "checkpoint": str(folder),
            "notes": record, "scope": "Hash consistency of copied records only; historical facts, source identity and scientific claims require judgment."}


# A number, a commit-like hash, or inline code naming a path, call, key or version.
HARD_MARKERS = re.compile(r"`[^`]*[./(:=@>][^`]*`|\b[0-9a-f]{7,40}\b|\d")
# Any inline code, a citation, or a word that claims an order, an extreme or a whole set.
FACT_MARKERS = re.compile(
    HARD_MARKERS.pattern + r"|`|\b(?:always|every|never|only|no|none|nothing|all|first|earliest|original|"
    r"oldest|newest|latest|most|least|neither|nor|both|same)\b", re.IGNORECASE)
AI_WORK = re.compile(r"\bAI\b")  # who or what did the work is a fact about the authors' process
CITATION = re.compile(r"\[\d+\](?:[,–-]\s*\[?\d+\]?)*|\[\d+(?:[,–-]\s*\d+)*\]|\^\d+")
QUOTE_SHARE = 0.5
# Words that set how far a sentence reaches; a quote may not leave one out.
SCOPE_WORDS = re.compile(r"\b(?:always|every|never|none|nothing|all|any|neither|everywhere|nowhere)\b", re.IGNORECASE)
# A statement that something is new. Restated as a description it would pass unchecked.
_WORK = r"(?:work|stud(?:y|ies)|papers?|articles?|comparisons?|evaluations?|measurements?|tools?)"
NOVELTY = re.compile(
    r"\bwe (?:add|contribute)\b|\bour contribution\b|\bnovelty\b|\b(?:is|are|was|were) novel\b|"
    # "a novel method", not the book: "compares one novel with the kernel".
    r"\bnovel\s+(?!(?:with|by|in|of|to|is|was|has|from|that|which|about|for|on|as|at|than|against|(?:and|or) (?:an?|the|one))\b)(?=[\w`])|\b(?:is|are) new\b(?! (?:in|since|with|to|and|for)\b)|"
    r"\bnew here\b|\bfirst to (?:compare|show|measure|study|report|describe|propose|evaluate|examine)\b|"
    r"\b(?:the|this) first " + _WORK + r"\b|\bto (?:the best of )?our knowledge\b|"
    r"\b(?:nobody|no one) (?:has|have|had)\b|\b(?:found|know of|aware of) no " + r"(?:\w+ ){0,2}" + _WORK + r"\b|"
    r"\bno (?:prior|earlier|previous|existing|published) (?:\w+ )?" + _WORK + r"\b|"
    r"\b(?:has|have) not (?:yet )?been (?:published|studied|compared|measured|reported|described)\b", re.IGNORECASE)
NOVELTY_CLAIM = re.compile(r"\b(?:no|nobody|none|not|never|first|new|novel|earlier|previous|prior)\b", re.IGNORECASE)
# A sentence ends here, unless the full stop belongs to an abbreviation. A citation
# (`.^6^ Next`, `.[6] Next`) may stand between the full stop and the next sentence, and
# so may a closing quotation mark (`release."[12] A renamed`), or the end of a bold or italic
# run-in label (`**Setup.** The`). A sentence may open with a lowercase tool name (`. tomlkit's`)
# when the full stop ends neither an abbreviation nor a single letter or digit.
_BEFORE_NUMBER = [form for word in (
    "no", "nos", "vol", "vols", "vs", "al", "cf", "ca", "approx", "resp", "incl", "etc", "pp", "ed", "eds", "fig", "figs", "sec",
    "secs", "eq", "eqs", "ch", "chap", "tab", "ref", "refs", "ver", "art", "app", "jan", "feb", "mar", "apr", "jun", "jul",
    "aug", "sep", "sept", "oct", "nov", "dec", r"e\.g", r"i\.e") for form in (word, word.capitalize())]
SENTENCE_END = re.compile(
    r"(?:(?:(?<=[.!?])(?<!e\.g\.)(?<!i\.e\.)(?<!\bvs\.)(?<!\bal\.)(?<!\bcf\.)(?<!\bFig\.)|(?<=[.!?]\*\*)|(?<=[.!?]__)"
    r"|(?<=[.!?]\*)|(?<=[.!?]_)|(?<=[.!?][\"”’])(?!\s+\[\d)|"
    + "|".join(rf"(?<=[.!?]{q}\^[\d,–-]{{{n}}}\^)|(?<=[.!?]{q}\[[\d,–-]{{{n}}}\])" for n in range(1, 10) for q in ("", r"[\"”’]"))
    + r")\s+(?=[A-Z\"(`\[*_])"
    r"|(?<=[\w`)\]’'][.!?])(?<!\b\w\.)(?<!\betc\.)(?<!\bapprox\.)(?<!\bresp\.)(?<!\bincl\.)(?<!\bvol\.)(?<!\bvs\.)(?<!\bal\.)(?<!\bcf\.)(?<!\bca\.)(?<!\bno\.)(?<!\bpp\.)(?<!\bed\.)(?<!\beds\.)(?<!\bviz\.)(?<!\bFig\.)(?<!\bSec\.)(?<!\bEq\.)(?<!\bCh\.)(?<!\be\.g\.)(?<!\bi\.e\.)(?<!\bw\.r\.t\.)(?<!\ba\.k\.a\.)\s+(?=[a-z])"
    # A sentence may also open with a number or a version (`. 3.29.5, which`), unless the number belongs to the
    # word before the full stop (`No. 5`, `Figs. 2`, `Jan. 5`, `Smith et al. 2020`).
    r"|(?<=[\w`)\]’'][.!?])(?<!\b\w\.)" + "".join(rf"(?<!\b{word}\.)" for word in _BEFORE_NUMBER) + r"\s+(?=\d))")
LIST_ITEM = re.compile(r"\s*(?:[-*+]|\d{1,2}[.)])\s+")
REFERENCE_LABEL = re.compile(r"(?m)^ {0,3}(?:[-*+]\s+)?(?=(?:\[\d+\]|\d+\.)\s)")
REFERENCE_HEADING = re.compile(
    r"(?mi)^ {0,3}(?:(#{1,6})[ \t]*(?:references|bibliography|works cited|literature cited)[ \t]*#*|"
    r"(?:\*\*|__)(?:references|bibliography)(?:\*\*|__):?)[ \t]*$")


def _flat(text: str) -> str:
    """Text with every run of whitespace as one space, so hard-wrapped lines compare equal."""
    return re.sub(r"\s+", " ", text).strip()


def _spans_sentences(quote: str) -> bool:
    """Whether a quote runs over several sentences or table rows; it then shows no single claim."""
    return bool(SENTENCE_END.search(quote.strip()) or re.search(r"\|[ \t]*\r?\n\s*\|", quote))


def factual_sentences(text: str, everything: bool = False) -> list[str]:
    """Sentences and table rows that look like checkable facts.

    A heuristic: the sentence cites a source, names a tool or product, or
    contains inline code, a commit-like hash, a number or a scope or order word
    ("every", "only", "first"). Plain prose without any of these is not
    listed unless everything is set. Every table row below the header and every
    entry of the reference list is listed: each states something a source
    settles. Front matter, headings, image lines and captions' figure numbers are
    skipped, and code blocks are compared with their sources instead
    (unmatched_excerpts).
    """
    body, references = _without_references(text)
    prose = re.sub(r"(?m)^(?:#|\||!\[).*$", "", body)
    # A capitalized word in mid-sentence is a name; the same word then also counts at a sentence start.
    names = set(re.findall(r"(?<=[a-z,;] )[A-Z][a-z]+[A-Za-z]*", prose)) - {"Figure", "Table", "Section", "I"}
    named = re.compile(r"\b(?:" + "|".join(sorted(map(re.escape, names))) + r")\b") if names else None
    found = []
    for block in _blocks(body):
        if re.match(r"[*_]*keywords?\b[*_]*\s*[:.\u2014]", block, re.IGNORECASE):
            continue
        if block.startswith("|"):
            rows = block.splitlines()
            # The row above the rule names the columns; it states nothing itself.
            if len(rows) > 1 and re.fullmatch(r"[|:\-\s]+", rows[1]):
                rows = rows[1:]
            for row in rows:
                if not re.fullmatch(r"[|:\-\s]+", row):
                    found.append(_flat(row))
            continue
        for sentence in SENTENCE_END.split(_flat(block)):
            plain = re.sub(r"^(?:Figure|Table)\s+\d+[.:]", "", sentence)
            plain = re.sub(r"^(?:First|Second|Third|Last),", "", plain)
            if (everything or AI_WORK.search(plain) or NOVELTY.search(plain) or CITATION.search(plain) or FACT_MARKERS.search(CITATION.sub("", plain))
                    or named and named.search(plain)) and re.search(r"\w", plain):
                found.append(sentence.strip())
    return found + references


FENCE = re.compile(r"(?ms)^[ \t]*(```+|~~~+)([^\n]*)\n(.*?)^[ \t]*\1[`~]*[ \t]*$")


def _blocks(body: str) -> list[str]:
    """Paragraphs, tables and single list items, without heading lines, image lines and quote marks."""
    lines = []
    for line in body.splitlines():
        line = re.sub(r"^ {0,3}(?:> ?)+", "", line)
        if re.match(r" {0,3}#{1,6}\s", line) or re.match(r"\s*!\[[^\]]*\]\([^)]*\)(?:\{[^}]*\})?\s*$", line):
            lines.append("")
        elif LIST_ITEM.match(line):
            lines += ["", LIST_ITEM.sub("", line, count=1)]
        elif line.lstrip().startswith("|") and lines and lines[-1].strip() and not lines[-1].lstrip().startswith("|"):
            lines += ["", line]
        else:
            lines.append(line)
    return [block.strip() for block in re.split(r"\n\s*\n", "\n".join(lines)) if block.strip()]


def _without_references(text: str) -> tuple[str, list[str]]:
    """Text without front matter, code blocks and the reference list, and the list's entries.

    Only the section itself is taken out: an appendix or a biography after it
    is read like any other text.
    """
    body = re.sub(r"(?s)\A---\n.*?\n---\n", "", text.replace("\r\n", "\n"))
    body = FENCE.sub("", body)
    heading = REFERENCE_HEADING.search(body)
    if heading is None:
        return body, []
    following = re.search(r"(?m)^#{1," + str(len(heading[1] or "######")) + r"}[ \t]+\S", body[heading.end():])
    end = heading.end() + following.start() if following else len(body)
    section = body[heading.end():end]
    # Without numbers, each paragraph or list item is one entry.
    entries = REFERENCE_LABEL.split(section)[1:] if REFERENCE_LABEL.search(section) else _blocks(section)
    return body[:heading.start()] + "\n\n" + body[end:], [_flat(entry) for entry in entries if entry.strip()]


def table_headers(text: str) -> list[str]:
    """Rows that name a table's columns: every cell below takes its meaning from them."""
    found = []
    for block in _blocks(_without_references(text)[0]):
        rows = block.splitlines()
        if block.startswith("|") and len(rows) > 2 and re.fullmatch(r"[|:\-\s]+", rows[1]):
            found.append(_flat(rows[0]))
    return found


def _readable(text: str) -> str:
    """Flat text in which a hard-wrapped blockquote reads like a paragraph."""
    return _flat(re.sub(r"(?m)^ {0,3}(?:> ?)+", "", text))


def _is_latex(path: Path) -> bool:
    return path.suffix.casefold() == ".tex"


def _code_text(text: str) -> str:
    """Code without whitespace and comment leaders, so a rewrapped excerpt still matches its source."""
    return "".join(re.sub(r"\s+", "", re.sub(r"^\s*(?://+|#+|\*+(?!/)|--)", "", line)) for line in text.splitlines())


def _unmatched_lines(lines: list[str], known: list[str], separate: bool) -> list[str]:
    def missing(part):
        return len(_code_text(part)) > 2 and not any(_code_text(part) in source for source in known)
    found = []
    for part in lines if separate else ["\n".join(lines)]:
        for piece in re.split(r"…|(?<![\w.])\.\.\.(?![\w.])", part):
            if missing(piece):
                own = [line.strip() for line in piece.splitlines() if line.strip()]
                # Name the changed lines; when each stands somewhere, lines between them were dropped or moved.
                found += [line for line in own if missing(line)] or own
    return found


def unmatched_excerpts(text: str, sources: list[str]) -> list[dict]:
    """Code blocks with lines that do not stand together in a cited source.

    `…` marks what an excerpt leaves out; between two marks the lines must be
    consecutive. A comment on the first line may say where the excerpt comes
    from. Commands, output and diffs are compared line by line.
    """
    known, found = [_code_text(source) for source in sources], []
    for block in FENCE.finditer(text.replace("\r\n", "\n")):
        kind = block[2].strip().split(" ")[0].casefold()
        lines = [line for line in block[3].splitlines() if line.strip()]
        if not lines:
            continue
        checked = lines
        if kind == "diff":
            checked = [re.sub(r"^[+-]", "", line) for line in lines if not re.match(r"@@|\+\+\+|---", line)]
        elif kind in {"sh", "bash", "shell", "console", "powershell", "text", "txt", ""}:
            checked = [re.sub(r"^\s*(?:\$|>|PS>)\s+", "", line) for line in lines]
        problems = _unmatched_lines(checked, known, checked is not lines)
        if problems and re.match(r"\s*(?://|#|--|/\*|<!--|;)", checked[0]):
            problems = _unmatched_lines(checked[1:], known, checked is not lines)
        if problems:
            found.append({"excerpt": lines[0].strip(), "lines": problems, "text": _flat(block[3])})
    return found


def _sentences_with(quote: str, sentences: list[str], headers: dict[str, str]) -> list[str]:
    quote = _flat(quote)
    found = [sentence for sentence in sentences if quote in sentence]
    return found + [header for row, header in headers.items() if row in found and header not in found]


def _row_headers(text: str) -> dict[str, str]:
    """Each table row with the header above it."""
    found = {}
    for block in _blocks(_without_references(text)[0]):
        rows = block.splitlines()
        if block.startswith("|") and len(rows) > 2 and re.fullmatch(r"[|:\-\s]+", rows[1]):
            found.update({_flat(row): _flat(rows[0]) for row in rows[2:]})
    return found


# What "we" knew, believed or chose: no source shows it, so a person has to confirm it.
FIRST_PERSON = re.compile(
    r"\b(?:we|I)\s+(?:\w+\s+)?(?:know|knew|believe|think|expect|expected|hope|suspect|remember|learned|heard|asked|talked|"
    r"interviewed|maintain)\b|\bour (?:users?|team|customers?|experience)\b", re.IGNORECASE)


def first_person_statements(text: str) -> list[str]:
    """Sentences in which the authors say what they know or believe; words they quote from someone else do not count."""
    return [s for s in factual_sentences(text, everything=True)
            if FIRST_PERSON.search(re.sub(r"\"[^\"]*\"|“[^”]*”", " ", s))]


def _covered(sentence: str, anchors: list[str], recorded: set[str] | None = None) -> bool:
    """Whether the quotes together cover the sentence, not just a fragment of it.

    At least half of its words must be quoted, and what is left may not hold a
    number, a hash, a code path or a scope word: those need a claim of their own.
    With recorded, words outside the quotes are accepted only when the verifier
    saw this very sentence; a condition edited afterwards reopens it.
    """
    if any(sentence in anchor for anchor in anchors):
        return True
    rest = list(sentence)
    for anchor in anchors:
        start = sentence.find(anchor)
        while start >= 0:
            rest[start:start + len(anchor)] = " " * len(anchor)
            start = sentence.find(anchor, start + 1)
    left = CITATION.sub("", "".join(rest))
    words = len(re.findall(r"\w+", CITATION.sub("", sentence)))
    left_words = len(re.findall(r"\w+", left))
    # A record made when two sentences were still read as one holds this sentence whole.
    if recorded is not None and (left_words or CITATION.search("".join(rest))) and not any(sentence in seen for seen in recorded):
        return False
    return words - left_words >= max(1, QUOTE_SHARE * words) and not HARD_MARKERS.search(left) and not SCOPE_WORDS.search(left)


def _anchors(quotes: list[str]) -> list[str]:
    # One claim cannot vouch for a whole paragraph: a quote over several sentences covers none of them.
    return [_flat(q) for q in quotes if q and q.strip() and not _spans_sentences(q)]


def _plain_sentences(text: str, quotes: list[str]) -> list[str]:
    """Prose sentences that carry no fact marker and that no quote covers."""
    anchors = _anchors(quotes)
    marked = set(factual_sentences(text))
    return [s for s in factual_sentences(text, everything=True)
            if s not in marked and not s.startswith(("|", "Keywords", "**Keywords")) and len(s.split()) > 3
            and not s.endswith("?") and not _covered(s, anchors)]


def _unbound(text: str, quotes: list[str], recorded: set[str] | None = None) -> list[str]:
    anchors = _anchors(quotes)
    whole = {_flat(q) for q in quotes if q} & set(_without_references(text)[1])  # An entry holds full stops of its own.
    found = [s for s in factual_sentences(text) if s not in whole and not _covered(s, anchors, recorded)]
    # Cells checked under other column names say something else now.
    return found + [header for header in (table_headers(text) if recorded else []) if header not in recorded]


# Signs that a dismissal is what its reason says. None of them is needed: a sentence
# without one is still dismissed, and listed as doubtful for a reader (_dismissal_doubt).
AUTHOR_VOICE = re.compile(r"\b(?:we|our|ours|us|I|my|authors?|(?:this|the) (?:article|paper|study|draft)|AI|generative)\b",
                          re.IGNORECASE)
# A commit-like hash: hexadecimal with at least one digit and one letter.
COMMIT_HASH = re.compile(r"\b(?=[0-9a-f]*\d)(?=[0-9a-f]*[a-f])[0-9a-f]{7,40}\b")
COUNTED = re.compile(r"(?<![\w.])\d[\d,]*\s+(?:[a-z-]+\s+){0,2}[a-z-]+s\b")
# "Table 2 shows" and "Section 3 lists" number a place, not a count.
LABELLED = re.compile(r"\b(?:Tables?|Figures?|Figs?\.|Sections?|Listings?|Appendix|Steps?)\s+\d+(?:\.\d+)*(?:(?:,| and)\s+\d+(?:\.\d+)*)*")


def _counted(sentence: str) -> bool:
    return bool(COUNTED.search(LABELLED.sub("", sentence)))
SCENARIO = re.compile(r"\b(?:imagine|suppose|consider|example|hypothetical|invented|for instance|follow (?:one|an?))\b",
                      re.IGNORECASE)


# "Figure 1. ", "Table 2: " or "**Table 2.** " opens a caption; "Figure 1 shows" does not.
CAPTION = re.compile(r"[*_]*(?:Figure|Fig\.|Table|Listing)\s+\d+(?:[.:][*_]*|[*_]+[.:]?)\s+")
CAPTION_KEY = re.compile(r"\b(?:marks?|denotes?|indicates?|means?|stands? for|shows?|gives?|lists?)\b", re.IGNORECASE)
# Advice opens with a verb or says who should act; a sentence that opens with its subject states something.
STATEMENT = re.compile(r"(?:the|it|its|this|that|these|those|they|an?|each|every|all|no|there)\b", re.IGNORECASE)
ADVICE = re.compile(r"\b(?:should|must|ought|needs? to|recommend\w*|suggest\w*|advi[cs]e\w*|better|worth|can|could|may)\b", re.IGNORECASE)
CATEGORY = re.compile(r"\s*(pointer|caption|question|recommendation|example|summary|author statement)\b", re.IGNORECASE)


def _section_of(sentence: str, text: str) -> tuple[str, str]:
    """Heading and body of the section that holds the sentence."""
    parts = re.split(r"(?m)^#{1,6}[ \t]+(.*)$", text)
    for heading, section in zip(["", *parts[1::2]], parts[::2], strict=True):
        if sentence in _flat(section):
            return heading.strip(), section
    return "", ""


def _caption(sentence: str, text: str) -> tuple[str, bool] | None:
    """The sentence without its "Table 1." label and whether it is the caption's title; None outside a caption."""
    body = CAPTION.sub("", sentence, count=1)
    for block in re.split(r"\n\s*\n", text.replace("\r\n", "\n")):
        flat = _flat(block)
        opening = CAPTION.match(flat)
        if opening and sentence in flat:
            return body, flat[opening.end():].startswith(body)
    return None


def _dismissal_problem(sentence: str, reason: str, identifiers: set, text: str) -> str | None:
    """Why a not_factual entry is refused, or None.

    Refused is only what a clear sign shows to be a fact about the world: a
    citation, a count, a commit, a statement that something is new, or a
    reason that names no category. A summary that names its claims is
    exempt: they carry its sources and counts. Whatever else looks wrong for
    its category is dismissed and listed for a reader (_dismissal_doubt).
    """
    category = CATEGORY.match(reason)
    if not category:
        return ("start the reason with pointer, caption, question, recommendation, example, summary (naming the claim ids it "
                "sums up) or author statement; anything else needs a claim")
    kind = category.group(1).lower()
    if kind == "question":
        return None
    if NOVELTY.search(sentence) and sentence not in _without_references(text)[1]:
        return "says that something is new; send it to the verifier as a claim of type novelty"
    if kind == "summary" and _summed(reason, identifiers):
        return None
    if CITATION.search(sentence) and kind != "pointer":
        return "cites a source; bind what the source says as a claim"
    if COMMIT_HASH.search(sentence) and not (kind == "author statement" and AUTHOR_VOICE.search(sentence)):
        return "names a commit; bind it as a claim to the commit card"
    if kind not in {"example", "recommendation"} and _counted((_caption(sentence, text) or (sentence,))[0]):
        return "gives a count; bind it as a claim to the record that shows it"
    return None


def _summed(reason: str, identifiers: set | dict) -> set:
    return set(re.findall(r"[\w.-]*\w", reason)) & {i for i in identifiers if isinstance(i, str)}


def _claim_texts(claims: list) -> dict:
    return {c["id"]: f"{c.get('claim', '')} {c.get('manuscript_quote', '')}" for c in claims
            if isinstance(c, dict) and isinstance(c.get("id"), str)}


def _dismissal_doubt(sentence: str, reason: str, identifiers: set, text: str) -> str | None:
    """Why an accepted dismissal does not look like its category, or None.

    Such a sentence stays dismissed, but check-claims sends it to the
    verifier and the bundle keeps it open until a reader has judged it.
    """
    kind = CATEGORY.match(reason).group(1).lower()
    if kind == "question":
        return None if re.search(r"\?[\"')\]]*$", sentence) else "is not a question"
    if kind == "pointer":
        if CITATION.search(sentence):
            return "cites a source next to the pointer"
        return None if re.search(r"\b(?:Figures?|Fig\.|Tables?|Sections?|Listings?|Appendix|below|above|following)\b", sentence,
                                 re.IGNORECASE) else "points to no figure, table, listing or section"
    if kind == "caption":
        caption = _caption(sentence, text)
        if caption is None:
            return "is not in a caption (a paragraph that opens with \"Figure 1.\" or \"Table 1.\")"
        return None if caption[1] or (CAPTION_KEY.search(caption[0]) and not re.search(r"\bthat\b", caption[0])) else (
            "is neither the caption's title nor a key to its marks, columns or rows")
    if kind == "recommendation":
        if re.search(r"\b(?:because|since)\b|, (?:as|which)\b", sentence, re.IGNORECASE):
            return "gives a reason next to the advice"
        return "reads as a statement, not as advice" if STATEMENT.match(sentence) and not ADVICE.search(sentence) else None
    if kind == "summary":
        named = _summed(reason, identifiers)
        if not named:
            return "names no ids of the claims it sums up"
        # With the claims at hand, what the summary counts or generalises has to stand in one of them.
        carried = " ".join(identifiers[i] for i in named) if isinstance(identifiers, dict) else sentence
        extra = [w for w in re.findall(r"(?<![\w.])\d[\d.,]*\d|(?<![\w.])\d|\b(?:always|never|every|all|none|no|only)\b",
                                      LABELLED.sub("", sentence), re.IGNORECASE)
                 if not re.search(rf"(?<!\w){re.escape(w)}(?!\w)", carried, re.IGNORECASE)]
        return f"says more than the claims it names ({', '.join(dict.fromkeys(extra))})" if extra else None
    if kind == "author statement":
        if not AUTHOR_VOICE.search(sentence):
            return "does not say that it is about the authors' own work"
        return "names a commit" if COMMIT_HASH.search(sentence) else None
    if "`" in sentence:
        return "names code next to the example"
    return None if SCENARIO.search(_section_of(sentence, text)[1]) else (
        "its section never tells the reader that this is an example (\"Suppose\", \"For example\")")


def _dismissals(rows: list, identifiers: set, text: str, unbound: list[str]) -> tuple[dict, list, list]:
    """Accepted reasons by sentence, the refused rows and the doubtful ones, for sentences that need a dismissal."""
    reasons, refused, doubtful = {}, [], []
    for row in rows:
        sentence = _flat(row["sentence"])
        problem = _dismissal_problem(sentence, row["reason"], identifiers, text)
        if problem is not None:
            if sentence in unbound:
                refused.append({"sentence": sentence, "reason": row["reason"], "problem": problem})
            continue
        reasons[sentence] = row["reason"]
        doubt = _dismissal_doubt(sentence, row["reason"], identifiers, text)
        if doubt and sentence in unbound:
            doubtful.append({"sentence": sentence, "reason": row["reason"], "doubt": doubt})
    return reasons, refused, doubtful


def dismissal_id(sentence: str) -> str:
    return "D" + hashlib.sha256(_flat(sentence).encode("utf-8")).hexdigest()[:8]


def _names_source(sources: object) -> bool:
    """Whether a ledger claim points at real lines; a placeholder is not a source."""
    return isinstance(sources, list) and bool(sources) and all(
        isinstance(s, dict) and all(isinstance(s.get(k), str) and s[k].strip() for k in ("path", "quote"))
        and all(s.get(k) is None or type(s[k]) is int for k in ("start_line", "end_line")) for s in sources)


def locate_quote(lines: list[str], quote: str) -> list[tuple[int, int]]:
    """First and last line of every place where the quote stands, whitespace aside."""
    starts, numbers, text = [], [], ""
    for number, line in enumerate(lines, 1):
        flat = _flat(line)
        if flat:
            text += " " if text else ""
            starts.append(len(text))
            numbers.append(number)
            text += flat
    needle = _flat(quote)
    if not needle:
        return []
    line_at = lambda offset: numbers[bisect.bisect_right(starts, offset) - 1]  # noqa: E731
    return [(line_at(m.start()), line_at(m.start() + len(needle) - 1)) for m in re.finditer(re.escape(needle), text)]


def _source_lines(data: bytes, path: Path) -> list[str]:
    """A source's lines as an editor or grep counts them: a form feed in a PDF's text starts no line."""
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise ValueError(f"{path.name} is not UTF-8 ({path}): save it as UTF-8 and cite that copy") from exc
    lines = re.split(r"\r\n|\r|\n", text)
    return lines[:-1] if lines[-1] == "" else lines


def _witness_lines(lines: list[str], start: object, end: object, quote: str) -> tuple[object, object, str | None]:
    """The witness's line range and what is wrong with it.

    The quote is literal text of the named lines, whitespace aside. Without
    line numbers it must stand in the file exactly once, and the report says where.
    """
    if start is None and end is None:
        places = locate_quote(lines, quote)
        if len(places) == 1:
            return places[0][0], places[0][1], None
        return None, None, "source_quote_mismatch" if not places else "source_quote_ambiguous"
    if end > len(lines) or _flat(quote) not in _flat("\n".join(lines[start - 1:end])):
        return start, end, "source_quote_mismatch"
    return start, end, None


# Openings that mean nothing to a verifier who cannot see the sentence before.
# "Neither the README nor the guide says" names both things itself.
DANGLING = re.compile(
    r"^(?:and |but |so |then |yet |also,? )?(?:it|its|they|them|their|this|that|these|those|he|she|both|neither(?![^.;]* nor )|each of|"
    r"the (?:former|latter|same|other|second|third|fourth|last|result|outcome|reason)|one of (?:them|these|those)|"
    r"none of (?:them|these|those)|here|there)\b", re.IGNORECASE)
CLAIM_WORDS = 35


def _claim_words(claim: str) -> int:
    """Plain words only: a version, hash, path, number, URL or code name can be as long as it has to be."""
    return sum(bool(re.fullmatch(r"[^\W\d_]+(?:['’-][^\W\d_]+)*", word.strip(".,;:!?()[]\"'“”‘’")))
               for word in re.sub(r"`[^`]*`", " ", claim).split())


def check_claims(manuscript: Path, lists: list[Path], ledger_path: Path | None = None,
                 earlier: list[Path] | tuple = (), output: Path | None = None) -> dict:
    """Problems in claim lists that would waste a verifier pass or hollow it out.

    With output, the list for the verifier is written there only when nothing
    is wrong, so a failed check leaves no file to send. Each entry then also
    holds `sentences`: the full sentence its quote stands in, so that the
    bundle can tell when the rest of the sentence changed after the check.
    """
    from submission_support import ASSUMED
    if output is not None:
        output = _absolute(output)
        if output.exists():
            raise ValueError(f"{output.name} exists; a list that was sent stays as it was, so name a new file")
    text = _absolute(manuscript).read_text(encoding="utf-8-sig")
    flat = _readable(text)
    latex = _is_latex(manuscript)  # Markup hides its sentences; only the quotes are checked.
    prose = "" if latex else text
    references, headers = _without_references(prose)[1], _row_headers(prose)
    problems, quotes, seen, accepted, recorded, novel, contexts = [], [], set(), [], set(), set(), []
    judged, leaning, doubtful = set(), {}, []
    sentences = factual_sentences(prose, everything=True)
    for path in [*earlier, *lists]:
        entries = json.loads(_absolute(path).read_text(encoding="utf-8-sig"))
        if not isinstance(entries, list) or not entries:
            raise ValueError(f"{path.name} must be a nonempty list of claims")
        for entry in entries:
            if not isinstance(entry, dict) or any(not isinstance(entry.get(k), str) or not entry[k].strip()
                                                  for k in ("id", "claim", "manuscript_quote")):
                raise ValueError(f"{path.name}: every claim needs id, claim and manuscript_quote")
            found, claim, quote = [], entry["claim"].strip(), entry["manuscript_quote"].strip()
            if entry["id"] in seen:
                found.append("id used twice")
            seen.add(entry["id"])
            if path in earlier:
                if entry.get("type") == "dismissal":
                    judged.add(_flat(quote))  # A verifier has seen this dismissal; it covers nothing.
                    continue
                for prior in _rechecked(entry):  # Read again since, with the passage of that time.
                    leaning.pop(prior, None)
                stale = entry.get("context")
                if isinstance(stale, str) and _flat(stale) not in flat and _flat(stale) not in _flat(text) and (
                        _flat(quote) in flat or _flat(quote) in _flat(text)):
                    leaning[entry["id"]] = claim
                quotes.append(quote)  # Already verified; its sentence may have changed since.
                recorded.update(s for s in entry.get("sentences") or [] if isinstance(s, str))
                if entry.get("type") == "novelty":
                    novel.update(s for s in entry.get("sentences") or [] if isinstance(s, str))
                continue
            accepted.append({**entry, "sentences": _sentences_with(quote, sentences, headers)})
            recorded.update(accepted[-1]["sentences"])
            if entry.get("type") == "novelty":
                if NOVELTY_CLAIM.search(claim):
                    novel.update(accepted[-1]["sentences"])
                else:
                    found.append("a novelty claim has to say what is new or was not done before, not describe the work")
            if _flat(quote) not in flat and _flat(quote) not in _flat(text):
                found.append("manuscript_quote is not in the manuscript")
            elif _spans_sentences(quote) and _flat(quote) not in references:
                found.append("manuscript_quote runs over several sentences; quote the one that states the claim")
            else:
                quotes.append(quote)
            if any(isinstance(entry.get(k), str) and ASSUMED.search(entry[k]) for k in ("claim", "where")):
                found.append("tells the verifier to accept or assume something")
            for prior in _rechecked(entry):
                leaning.pop(prior, None)
            if DANGLING.match(claim):
                found.append("opens with a word that refers to text the verifier does not see; name the thing")
            if entry.get("type") != "reference" and _claim_words(claim) > CLAIM_WORDS:
                found.append(f"over {CLAIM_WORDS} words, not counting numbers, versions, hashes, paths and code; "
                             "split it into one fact per claim")
            context = entry.get("context")
            if context is not None:
                if not isinstance(context, str) or not _flat(context) or (
                        _flat(context) not in flat and _flat(context) not in _flat(text)):
                    found.append("context is not a passage of the manuscript")
                else:
                    contexts.append((entry["id"], claim, _flat(context)))
            if found:
                problems.append({"id": entry["id"], "claim": claim[:120], "problems": found})
    for entry in accepted:
        if any(NOVELTY.search(s) and s not in novel and s not in references for s in entry["sentences"]):
            problems.append({"id": entry["id"], "claim": entry["claim"].strip()[:120], "problems": [
                "its sentence says that something is new; add an entry of type novelty that keeps that statement"]})
    # A passage that claims lean on is checked itself: every sentence of it stands in a claim.
    anchors, marked = _anchors(quotes), factual_sentences(prose)
    for identifier, claim, context in contexts:
        if any(not _covered(s, anchors) for s in marked if s in context or context in s):
            problems.append({"id": identifier, "claim": claim[:120], "problems": [
                "its context holds a sentence that no claim quotes; the passage has to be verified too"]})
    # Said now, not at bundle time: the verifier read these with a passage that has changed since.
    problems += [{"id": identifier, "claim": claim[:120], "problems": [
        "its context passage is no longer in the manuscript; add an entry to this list that rechecks it with the passage as it is now"]}
        for identifier, claim in leaning.items()]
    uncovered, without_source = _unbound(prose, quotes, recorded), []
    if ledger_path:
        ledger = json.loads(_absolute(ledger_path).read_text(encoding="utf-8-sig"))
        if not isinstance(ledger, dict) or not isinstance(ledger.get("claims"), list):
            raise ValueError("The claim ledger must be an object with a claims list")
        identifiers = _claim_texts(ledger.get("claims", []))
        dismissed, _, doubtful = _dismissals(ledger.get("not_factual", []), identifiers, text, uncovered)
        uncovered = [s for s in uncovered if s not in dismissed]
        # A reader judges what the wording does not settle: the verifier gets each doubtful dismissal once.
        accepted += [{"id": dismissal_id(row["sentence"]), "type": "dismissal", "where": "the sentence itself",
                      "claim": "The quoted sentence of the article states no fact about the studied project, another tool or the "
                               "world that a source could confirm or refute. The authors dismissed it as: " + row["reason"],
                      "manuscript_quote": row["sentence"], "sentences": [row["sentence"]]}
                     for row in doubtful if row["sentence"] not in judged]
        # The ledger comes first: filled in after verification, its sources are
        # picked to fit sentences that are already fixed.
        without_source = [s for s in _unbound(prose, [
            c["manuscript_quote"] for c in ledger.get("claims", [])
            if isinstance(c, dict) and isinstance(c.get("manuscript_quote"), str) and _names_source(c.get("sources"))]) if s not in dismissed]
    verified = not (problems or uncovered or without_source)
    if output is not None and verified:
        with output.open("x", encoding="utf-8", newline="\n") as stream:
            stream.write(json.dumps(accepted, ensure_ascii=False, indent=2) + "\n")
    return {"claims": len(seen), "verified": verified, "sentences_compared": not latex,
            "output": str(output) if output is not None and verified else None, "problems": problems,
            "uncovered_sentences": uncovered, "sentences_without_ledger_source": without_source,
            "doubtful_dismissals": doubtful}


def evidence(root: Path, ledger_path: Path, output_dir: Path) -> dict:
    """Check literal manuscript/source bindings without asserting entailment."""
    root = _absolute(root)
    ledger, ledger_hash = _json_snapshot(ledger_path)
    ledger_path = ledger_path.resolve()
    manuscript = _relative(root, ledger.get("manuscript"))
    snapshot = manuscript.read_bytes()
    text = snapshot.decode("utf-8-sig")
    initial = hashlib.sha256(snapshot).hexdigest()
    claims = ledger.get("claims")
    if not isinstance(claims, list) or not claims:
        raise ValueError("Evidence ledger requires a nonempty claims list")
    dismissed = ledger.get("not_factual", [])
    if not isinstance(dismissed, list) or any(
            not isinstance(row, dict) or any(not isinstance(row.get(k), str) or not row[k].strip()
                                             for k in ("sentence", "reason")) for row in dismissed):
        raise ValueError("not_factual must list objects with a sentence and a reason")
    prose_text = "" if _is_latex(manuscript) else text  # Only quotes are checked in LaTeX markup.
    unbound = _unbound(prose_text, [c.get("manuscript_quote") for c in claims if isinstance(c, dict)
                              and isinstance(c.get("manuscript_quote"), str)])
    reasons, refused, doubtful = _dismissals(dismissed, _claim_texts(claims), text, unbound)
    output, identifiers, snapshots = [], set(), {}
    for claim in claims:
        if not isinstance(claim, dict) or not isinstance(claim.get("id"), str) or not claim["id"] or claim["id"] in identifiers:
            raise ValueError("Every claim requires a distinct nonempty string id")
        identifiers.add(claim["id"])
        if claim.get("kind") not in KINDS or not isinstance(claim.get("claim"), str) or not claim["claim"].strip():
            raise ValueError("Every claim requires text and an explicit evidence kind")
        anchor = claim.get("manuscript_quote")
        if not isinstance(anchor, str) or not anchor:
            raise ValueError("Every claim requires a literal manuscript_quote")
        sources = claim.get("sources")
        if not isinstance(sources, list):
            raise ValueError("Claim sources must be a list")
        issues = [] if _flat(anchor) in _flat(text) or _flat(anchor) in _readable(text) else ["manuscript_quote_not_found"]
        if not sources:
            issues.append("no_source_bindings")
        witnesses = []
        for source in sources:
            if not isinstance(source, dict):
                raise ValueError("Source witness must be an object")
            path = _relative(root, source.get("path"))
            start, end, quote = source.get("start_line"), source.get("end_line"), source.get("quote")
            if not isinstance(quote, str) or not quote.strip() or (start is None) != (end is None) or (start is not None and (
                    type(start) is not int or type(end) is not int or not 1 <= start <= end)):
                raise ValueError("Source witness requires a nonempty quote and, when given, positive start_line and end_line")
            status = []
            if path not in snapshots:
                data = path.read_bytes() if path.is_file() else None
                snapshots[path] = (data, hashlib.sha256(data).hexdigest() if data is not None else None)
            data, observed_hash = snapshots[path]
            if data is None:
                status.append("missing_source")
            else:
                start, end, problem = _witness_lines(_source_lines(data, path), start, end, quote)
                if problem:
                    status.append(problem)
                if source.get("sha256") is not None and source["sha256"] != observed_hash:
                    status.append("source_hash_mismatch")
            witnesses.append({**source, "start_line": start, "end_line": end, "observed_sha256": observed_hash, "issues": status})
            issues.extend(status)
        output.append({**claim, "sources": witnesses, "issues": sorted(set(issues)), "bindings_match": not issues})
    if digest_file(manuscript) != initial:
        raise ValueError("Manuscript changed during evidence inspection")
    if digest_file(ledger_path) != ledger_hash:
        raise ValueError("Claim ledger changed during evidence inspection")
    for path, (_, observed_hash) in snapshots.items():
        if (digest_file(path) if path.is_file() else None) != observed_hash:
            raise ValueError("Evidence source changed during inspection")
    invented = {_flat(row["sentence"]) for row in dismissed if re.match(r"\s*example\b", row["reason"], re.IGNORECASE)}
    excerpts = unmatched_excerpts(
        prose_text, [data.decode("utf-8-sig", errors="replace") for data, _ in snapshots.values() if data is not None])
    openings = [_flat(row["excerpt"]) for row in excerpts]
    # One dismissal clears one block: its whole text, or a first line that no other block shares.
    excerpts = [row for row in excerpts if row["text"] not in invented
                and not (_flat(row["excerpt"]) in invented and openings.count(_flat(row["excerpt"])) == 1)]
    folder = _new_folder(output_dir)
    report = {"manuscript": ledger["manuscript"], "manuscript_sha256": initial, "claims": output,
              "ledger_path": ledger_path.relative_to(root).as_posix() if ledger_path.is_relative_to(root) else None,
              "ledger_sha256": ledger_hash,
              "bindings_match": all(item["bindings_match"] for item in output),
              # Heuristic: sentences naming code, commits or numbers that no
              # claim's manuscript_quote covers. Bind each, cut it, or record in
              # the ledger's not_factual why it states nothing checkable. A
              # dismissal matches the whole sentence, so an edit reopens it.
              "unbound_factual_sentences": [s for s in unbound if s not in reasons],
              "not_factual": [{"sentence": s, "reason": reasons[s]} for s in unbound if s in reasons],
              "refused_dismissals": refused,
              # Dismissed, but nothing in the sentence shows that it is what its reason says. check-claims
              # sends each to the verifier, and the bundle keeps it open until one has judged it.
              "doubtful_dismissals": doubtful,
              # Lines of code blocks that stand in no source the ledger cites.
              "unmatched_excerpts": excerpts,
              # What the markers miss. Not a gate: read each once for a checkable fact.
              "plain_sentences": _plain_sentences(prose_text, [c["manuscript_quote"] for c in claims]),
              "scope": "Literal location/hash checks only. Matching witnesses do not establish claim truth, novelty, runtime observation or scientific entailment."}
    _write(folder / "evidence.json", report)
    prose = ["# Claim and source bindings", "", report["scope"], "",
             f"Manuscript: {report['manuscript']}", "", f"Manuscript SHA-256: `{initial}`", ""]
    for item in output:
        prose += ["## " + item["id"], "", item["claim"], "", "Kind: " + item["kind"],
                  "", "Binding status: " + ("matches" if item["bindings_match"] else ", ".join(item["issues"])), ""]
        prose += [f"- {s['path']}:{s['start_line'] or '?'}–{s['end_line'] or '?'} ({', '.join(s['issues']) or 'matches'})" for s in item["sources"]]
    prose += ["## Factual sentences without a claim", "",
              "Heuristic: sentences that cite, name a tool, code or number, or claim an order or a whole set, that no "
              "manuscript_quote covers. Bind each to a source in the ledger, cut it, or list it under the ledger's "
              "not_factual with the reason it states nothing checkable.", ""]
    prose += ["- " + sentence for sentence in report["unbound_factual_sentences"]] or ["None found."]
    if report["not_factual"]:
        prose += ["", "## Dismissed as not factual by the author", ""]
        prose += [f"- {row['sentence']} ({row['reason']})" for row in report["not_factual"]]
    if refused:
        prose += ["", "## Dismissals refused", ""]
        prose += [f"- {row['sentence']} ({row['problem']})" for row in refused]
    if doubtful:
        prose += ["", "## Dismissals a reader has to judge", ""]
        prose += [f"- {row['sentence']} ({row['reason']}; {row['doubt']})" for row in doubtful]
    if excerpts:
        prose += ["", "## Code excerpts that differ from the cited sources", "",
                  "Copy the lines from a source that a claim cites, marking omissions with …; or, for invented code, list the "
                  "block's first line (its whole text, if another block opens the same way) under not_factual with a reason starting \"example\".", ""]
        prose += [f"- `{row['excerpt']}`: " + " / ".join(f"`{line}`" for line in row["lines"][:5]) for row in excerpts]
    prose += ["", "## Plain sentences with no claim", "",
              "Nothing in these marks a fact, so they block nothing. Read each once: add a claim for any that says what "
              "the code, a tool, a person or a run does or did.", ""]
    prose += ["- " + sentence for sentence in report["plain_sentences"]] or ["None found."]
    with (folder / "evidence.md").open("x", encoding="utf-8", newline="\n") as stream:
        stream.write("\n".join(prose) + "\n")
    _manifest(folder)
    return {"output_dir": str(folder), "bindings_match": report["bindings_match"], "claim_count": len(output),
            "unbound_factual_sentences": len(report["unbound_factual_sentences"]),
            "refused_dismissals": len(refused), "doubtful_dismissals": len(doubtful), "unmatched_excerpts": len(excerpts), "plain_sentences": len(report["plain_sentences"])}


def _structure(text: str) -> dict:
    return {"headings": re.findall(r"^#{1,6}\s+(.+)$", text, flags=re.MULTILINE),
            "citation_labels": sorted(set(re.findall(r"\[(\d+)\]", text)), key=int),
            "markdown_table_count": len(re.findall(r"^\s*\|?\s*:?-{3,}:?\s*\|(?:\s*:?-{3,}:?\s*\|?)+\s*$", text, flags=re.MULTILINE))}


def compare(before: Path, after: Path, output_dir: Path) -> dict:
    before, after = _absolute(before), _absolute(after)
    old_hash, new_hash = digest_file(before), digest_file(after)
    old, new = before.read_text(encoding="utf-8-sig"), after.read_text(encoding="utf-8-sig")
    changes = difflib.unified_diff(old.splitlines(keepends=True), new.splitlines(keepends=True),
                                   fromfile=before.name, tofile=after.name)
    patch = "".join(line if line.endswith("\n") else line + "\n\\ No newline at end of file\n"
                    for line in changes)
    if digest_file(before) != old_hash or digest_file(after) != new_hash:
        raise ValueError("Manuscript changed during comparison")
    folder = _new_folder(output_dir)
    report = {"before": {"sha256": old_hash, **_structure(old)}, "after": {"sha256": new_hash, **_structure(new)},
              "identical_bytes": old_hash == new_hash,
              "scope": "Text and structural differences, not a judgment of scientific improvement, author approval or a new review."}
    _write(folder / "comparison.json", report)
    with (folder / "changes.diff").open("x", encoding="utf-8", newline="\n") as stream:
        stream.write(patch)
    _manifest(folder)
    return {"output_dir": str(folder), "identical_bytes": report["identical_bytes"]}


def _sha256(value: object, label: str) -> str:
    if not isinstance(value, str) or re.fullmatch(r"[0-9a-f]{64}", value) is None:
        raise ValueError(f"{label} must be a lowercase SHA-256 digest")
    return value


def impact(root: Path, evidence_path: Path, output_dir: Path, *, manuscript_name: str | None = None,
           focus_path: Path | None = None) -> dict:
    """Locate claims needing attention after changes, without reading for the agent."""
    root = _absolute(root)
    prior, prior_hash = _json_snapshot(evidence_path)
    original_manuscript_hash = _sha256(prior.get("manuscript_sha256"), "Prior manuscript_sha256")
    manuscript_name = manuscript_name or prior.get("manuscript")
    manuscript = _relative(root, manuscript_name)
    manuscript_bytes = manuscript.read_bytes()
    manuscript_hash = hashlib.sha256(manuscript_bytes).hexdigest()
    text = manuscript_bytes.decode("utf-8-sig")
    claims = prior.get("claims")
    if not isinstance(claims, list) or not claims:
        raise ValueError("Prior evidence report requires a nonempty claims list")
    ids = [claim.get("id") for claim in claims if isinstance(claim, dict)]
    if len(ids) != len(claims) or any(not isinstance(value, str) or not value for value in ids) or len(set(ids)) != len(ids):
        raise ValueError("Prior claims require distinct nonempty string ids")
    focus = {"question": None, "claim_ids": [], "source_paths": []}
    focus_hash = None
    if focus_path is not None:
        focus, focus_hash = _json_snapshot(focus_path)
        if set(focus) != {"question", "claim_ids", "source_paths"} or not isinstance(focus["question"], str) or not focus["question"].strip():
            raise ValueError("Focus requires question, claim_ids and source_paths")
        for key in ("claim_ids", "source_paths"):
            if not isinstance(focus[key], list) or any(not isinstance(value, str) or not value for value in focus[key]) or len(set(focus[key])) != len(focus[key]):
                raise ValueError("Focus selections must be distinct nonempty string lists")
        if not set(focus["claim_ids"]) <= set(ids):
            raise ValueError("Focused claim ids must occur in the prior evidence report")
        if not focus["claim_ids"] and not focus["source_paths"]:
            raise ValueError("Select claims or sources for the new question; relevance is not inferred")
    snapshots = {}

    def snapshot(name):
        path = _relative(root, name)
        if path not in snapshots:
            data = path.read_bytes() if path.is_file() else None
            snapshots[path] = (data, hashlib.sha256(data).hexdigest() if data is not None else None)
        return snapshots[path]

    focused_sources = {_relative(root, name) for name in focus["source_paths"]}
    selected = [{"path": name, "observed_sha256": snapshot(name)[1],
                 "status": "selected_for_reading" if snapshot(name)[1] is not None else "missing",
                 "requires_reading_for_question": True}
                for name in focus["source_paths"]]
    rows, changed, missing = [], set(), set()
    for claim in claims:
        anchor, sources = claim.get("manuscript_quote"), claim.get("sources")
        if not isinstance(anchor, str) or not anchor or not isinstance(sources, list):
            raise ValueError("Prior claims require a manuscript_quote and source list")
        reasons = []
        if claim.get("bindings_match") is not True:
            reasons.append("prior_claim_binding_unverified")
        if _flat(anchor) not in _flat(text):
            reasons.append("manuscript_quote_not_found")
        if claim["id"] in focus["claim_ids"]:
            reasons.append("selected_for_new_question")
        if not sources:
            reasons.append("no_source_bindings")
        witnesses = []
        for source in sources:
            if not isinstance(source, dict):
                raise ValueError("Prior source witness must be an object")
            name = source.get("path")
            path = _relative(root, name)
            start, end, quote = source.get("start_line"), source.get("end_line"), source.get("quote")
            if type(start) is not int or type(end) is not int or not 1 <= start <= end or not isinstance(quote, str) or not quote:
                raise ValueError("Prior witness requires positive start_line/end_line and literal quote")
            expected = source.get("observed_sha256")
            if expected is not None:
                _sha256(expected, "Prior observed_sha256")
            data, observed = snapshot(name)
            issues = []
            if expected is None or source.get("issues") != []:
                issues.append("prior_source_binding_unverified")
            if observed is None:
                issues.append("missing_source")
                missing.add(name)
            elif expected != observed:
                issues.append("source_changed" if expected is not None else "source_newly_available")
                changed.add(name)
            # Check each supplied witness against the retained source snapshot.
            matches = False
            if data is not None:
                try:
                    matches = _witness_lines(_source_lines(data, path), start, end, quote)[2] is None
                except ValueError:
                    matches = False
                if not matches:
                    issues.append("source_quote_mismatch")
            if path in focused_sources:
                issues.append("selected_for_new_question")
            witnesses.append({"path": name, "start_line": start, "end_line": end,
                              "previous_sha256": expected, "observed_sha256": observed,
                              "quote_matches": matches, "issues": issues})
            reasons.extend(issues)
        reasons = sorted(set(reasons))
        rows.append({"id": claim["id"], "claim": claim.get("claim"), "manuscript_quote": anchor,
                     "manuscript_quote_present": anchor in text, "sources": witnesses,
                     "status": "review_needed" if reasons else "bindings_reusable", "reasons": reasons})
    if digest_file(manuscript) != manuscript_hash or digest_file(evidence_path) != prior_hash or focus_path is not None and digest_file(focus_path) != focus_hash:
        raise ValueError("Impact inputs changed during inspection")
    for path, (_, observed) in snapshots.items():
        if (digest_file(path) if path.is_file() else None) != observed:
            raise ValueError("Impact source changed during inspection")
    needs_review = [row["id"] for row in rows if row["status"] == "review_needed"]
    reusable = [row["id"] for row in rows if row["status"] == "bindings_reusable"]
    report = {"format_version": 1, "created_at": datetime.now(timezone.utc).isoformat(),
              "prior_evidence_sha256": prior_hash, "prior_manuscript_sha256": original_manuscript_hash,
              "current_manuscript": {"path": manuscript_name, "sha256": manuscript_hash},
              "manuscript_bytes_changed": original_manuscript_hash != manuscript_hash,
              "question_focus": focus, "selected_sources": selected, "claims": rows,
              "review_needed_claim_ids": needs_review, "reusable_binding_claim_ids": reusable,
              "changed_source_paths": sorted(changed), "missing_source_paths": sorted(missing),
              "scientific_review_reassigned": False,
              "scope": "Supplied prior witness hashes and current literal anchors only. Reusable means unchanged literal bindings, not scientific validity, source identity, complete reading or an old review covering new manuscript bytes. New-question relevance is explicitly selected, never inferred. A changed source conservatively flags every dependent claim even if its quote remains present."}
    folder = _new_folder(output_dir)
    _write(folder / "impact.json", report)
    prose = ["# Evidence change impact", "", report["scope"], "",
             f"Current manuscript: {manuscript_name}", "", f"SHA-256: `{manuscript_hash}`", "",
             "| Claim | Literal binding status | Reasons |", "| --- | --- | --- |"]
    prose += [f"| {row['id'].replace('|', '&#124;')} | {row['status']} | {', '.join(row['reasons']) or 'none'} |" for row in rows]
    if focus["question"] is not None:
        prose += ["", "## Selected new question", "", focus["question"], "",
                  "Selected sources require reading for this question; relevance was supplied explicitly.", ""]
        prose += [f"- {item['path']}: {item['status']}" for item in selected] or ["Claims selected directly."]
    prose += ["", "Changed sources: " + (", ".join(sorted(changed)) or "none"),
              "", "Missing sources: " + (", ".join(sorted(missing)) or "none"), ""]
    with (folder / "impact.md").open("x", encoding="utf-8", newline="\n") as stream:
        stream.write("\n".join(prose))
    _manifest(folder)
    return {"output_dir": str(folder), "claim_count": len(rows),
            "review_needed_claim_count": len(needs_review), "reusable_binding_claim_count": len(reusable),
            "existing_inputs_modified": False}


def status(root: Path, state_path: Path, output_dir: Path) -> dict:
    """Summarize explicit artifacts and their version bindings, without judging quality."""
    root, state = _absolute(root), _json(state_path)
    required = {"project", "question", "current_manuscript", "artifacts", "remaining_tasks", "historical_counts"}
    if set(state) != required or any(not isinstance(state[k], str) or not state[k].strip() for k in ("project", "question")):
        raise ValueError("Status requires project, question, current_manuscript, artifacts, remaining_tasks and historical_counts")
    if not isinstance(state["historical_counts"], dict) or not isinstance(state["remaining_tasks"], list) or any(not isinstance(x, str) for x in state["remaining_tasks"]):
        raise ValueError("Status requires supplied historical_counts and a remaining_tasks string list")
    manuscript = _relative(root, state["current_manuscript"])
    if not manuscript.is_file():
        raise ValueError("Current manuscript must be an existing regular file")
    manuscript_hash = digest_file(manuscript)
    if not isinstance(state["artifacts"], list) or not state["artifacts"]:
        raise ValueError("Status requires a nonempty explicit artifacts list")
    rows, identifiers = [], set()
    for item in state["artifacts"]:
        if not isinstance(item, dict) or set(item) - {"id", "role", "path", "sha256", "manuscript_sha256"}:
            raise ValueError("Artifact supports id, role, path, sha256 and optional manuscript_sha256")
        if any(not isinstance(item.get(k), str) or not item[k].strip() for k in ("id", "role")) or item["id"] in identifiers:
            raise ValueError("Artifacts require a distinct id and nonempty role")
        identifiers.add(item["id"])
        expected = _sha256(item.get("sha256"), "Artifact sha256")
        bound = item.get("manuscript_sha256")
        if bound is not None:
            _sha256(bound, "Artifact manuscript_sha256")
        path = _relative(root, item.get("path"))
        observed = digest_file(path) if path.is_file() else None
        if observed is None:
            condition = "missing"
        elif observed != expected:
            condition = "changed"
        elif path == manuscript or bound == manuscript_hash:
            condition = "current"
        elif bound is not None:
            condition = "stale"
        else:
            condition = "unbound"
        rows.append({**item, "observed_sha256": observed, "status": condition})
    if digest_file(manuscript) != manuscript_hash:
        raise ValueError("Current manuscript changed while preparing status")
    for item in rows:
        path = _relative(root, item["path"])
        if (digest_file(path) if path.is_file() else None) != item["observed_sha256"]:
            raise ValueError("An artifact changed while preparing status")
    summary = {name: sum(item["status"] == name for item in rows) for name in ("current", "stale", "changed", "missing", "unbound")}
    report = {"format_version": 1, "created_at": datetime.now(timezone.utc).isoformat(),
              "project": state["project"], "question": state["question"],
              "current_manuscript": {"path": state["current_manuscript"], "sha256": manuscript_hash},
              "artifacts": rows, "artifact_counts": summary, "remaining_tasks": state["remaining_tasks"],
              "historical_counts": state["historical_counts"],
              "scope": "Explicit selected files and supplied manuscript bindings only. Current means matching bytes and version binding, not quality, approval or readiness. Historical counts are retained verbatim, not recalculated or an execution budget."}
    folder = _new_folder(output_dir)
    _write(folder / "status.json", report)
    prose = ["# Research status", "", report["project"], "", report["question"], "",
             f"Current manuscript: {state['current_manuscript']}", "", f"SHA-256: `{manuscript_hash}`", "",
             "| Artifact | Role | Status |", "| --- | --- | --- |"]
    prose += [f"| {item['path'].replace('|', '&#124;')} | {item['role'].replace('|', '&#124;')} | {item['status']} |" for item in rows]
    prose += ["", "## Remaining work", ""] + ["- " + task for task in state["remaining_tasks"]]
    prose += ["", "Historical counts (supplied): `" + json.dumps(state["historical_counts"], ensure_ascii=False) + "`", "", report["scope"], ""]
    with (folder / "status.md").open("x", encoding="utf-8", newline="\n") as stream:
        stream.write("\n".join(prose))
    _manifest(folder)
    return {"output_dir": str(folder), "artifact_counts": summary, "existing_inputs_modified": False}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    c = commands.add_parser("repository", help="Retain selected GitHub source files at one commit without executing project code")
    c.add_argument("--url", required=True)
    c.add_argument("--ref", help="Existing branch, tag or full 40-character commit SHA; otherwise the remote default branch")
    chosen = c.add_mutually_exclusive_group(required=True)
    chosen.add_argument("--paths", nargs="+", help="Explicit tracked repository files to retain after inspecting the tree")
    chosen.add_argument("--all", action="store_true", dest="everything",
                        help="Every tracked regular file, for claims about the whole project")
    c.add_argument("--output-dir", type=Path, required=True)
    c = commands.add_parser("history", help="Retain the full commit history as commit cards and per-path histories")
    c.add_argument("--url", required=True)
    c.add_argument("--ref", help="Branch, tag or full 40-character commit SHA; otherwise the remote default branch")
    c.add_argument("--follow", nargs="*", action="extend", default=[], help="Repository paths whose history (with line counts) to retain")
    c.add_argument("--output-dir", type=Path, required=True)
    c = commands.add_parser("records", help="Save chosen public GitHub issues and pull requests, with comments and reviews, as quotable text")
    c.add_argument("--url", required=True)
    c.add_argument("--numbers", type=int, nargs="+", required=True, help="Issue and pull request numbers")
    c.add_argument("--output-dir", type=Path, required=True)
    c = commands.add_parser("handover", help="Copy what a challenger, reviewer or verifier gets into a new folder, and nothing else")
    c.add_argument("--root", type=Path, required=True)
    c.add_argument("--role", choices=("challenger", "reviewer", "verifier"), required=True)
    c.add_argument("--claims", help="Verifier only: the root-relative claims-to-verify file")
    c.add_argument("--include", nargs="*", default=[], help="Further root-relative files or folders this reader needs")
    c.add_argument("--output-dir", type=Path, required=True)
    c = commands.add_parser("checkpoint")
    c.add_argument("--root", type=Path, required=True)
    c.add_argument("--state", type=Path, required=True)
    c.add_argument("--output-dir", type=Path, required=True)
    c = commands.add_parser("resume")
    c.add_argument("--checkpoint", type=Path, required=True)
    c = commands.add_parser("evidence")
    c.add_argument("--root", type=Path, required=True)
    c.add_argument("--ledger", type=Path, required=True)
    c.add_argument("--output-dir", type=Path, required=True)
    c = commands.add_parser("check-claims", help="Check claims-to-verify files before a verifier sees them")
    c.add_argument("--manuscript", type=Path, required=True)
    c.add_argument("--claims", type=Path, nargs="+", required=True, help="The claims-to-verify file(s) about to be sent")
    c.add_argument("--earlier", type=Path, nargs="*", default=[], help="Lists verified before; they count for coverage only")
    c.add_argument("--ledger", type=Path, required=True,
                   help="Claim ledger: every factual sentence needs a source or a not_factual entry there first")
    c.add_argument("--output", type=Path, help="New file for the verifier; written only when the check passes")
    c = commands.add_parser("compare")
    c.add_argument("--before", type=Path, required=True)
    c.add_argument("--after", type=Path, required=True)
    c.add_argument("--output-dir", type=Path, required=True)
    c = commands.add_parser("status")
    c.add_argument("--root", type=Path, required=True)
    c.add_argument("--state", type=Path, required=True)
    c.add_argument("--output-dir", type=Path, required=True)
    c = commands.add_parser("impact")
    c.add_argument("--root", type=Path, required=True)
    c.add_argument("--evidence", type=Path, required=True)
    c.add_argument("--manuscript", help="Current root-relative manuscript; otherwise uses the prior report path")
    c.add_argument("--focus", type=Path, help="Explicit question, claim_ids and source_paths selections")
    c.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        if args.command == "repository":
            from _repository_snapshot import capture_repository
            result = capture_repository(args.url, args.output_dir, paths=args.paths, ref=args.ref,
                                        everything=args.everything)
            if len(result["sources"]) > 20:  # The full list is in repository.json; hundreds of entries bury the summary.
                result = {**result, "sources": f"{len(result['sources'])} files, listed in repository.json"}
        elif args.command == "history":
            from _repository_history import capture_history
            result = capture_history(args.url, args.output_dir, ref=args.ref, follow=args.follow)
        elif args.command == "records":
            from _records import capture_records
            result = capture_records(args.url, args.numbers, _absolute(args.output_dir))
        elif args.command == "handover":
            from _handover import hand_over
            result = hand_over(args.root, args.role, args.output_dir, claims=args.claims, include=args.include)
        elif args.command == "checkpoint":
            result = checkpoint(args.root, args.state, args.output_dir)
        elif args.command == "resume":
            result = resume(args.checkpoint)
        elif args.command == "evidence":
            result = evidence(args.root, args.ledger, args.output_dir)
        elif args.command == "check-claims":
            result = check_claims(args.manuscript, args.claims, args.ledger, args.earlier, args.output)
        elif args.command == "status":
            result = status(args.root, args.state, args.output_dir)
        elif args.command == "impact":
            result = impact(args.root, args.evidence, args.output_dir,
                            manuscript_name=args.manuscript, focus_path=args.focus)
        else:
            result = compare(args.before, args.after, args.output_dir)
    except (OSError, ValueError, TypeError, KeyError) as exc:
        print(json.dumps({"error": str(exc)}, ensure_ascii=True), file=sys.stderr)
        return 2
    print(json.dumps(result, ensure_ascii=True, indent=2))
    return 1 if False in (result.get("verified"), result.get("bindings_match"), result.get("complete")) else 0


if __name__ == "__main__":
    raise SystemExit(main())
