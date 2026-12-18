"""Copy what an independent reader gets, and nothing that would lead it.

A challenger, a reviewer and a verifier each start in a fresh context with a
folder of their own. What is left out matters as much as what goes in: a
verifier that sees the draft or the ledger repeats the author's reading.
"""

import fnmatch
import json
import os
from pathlib import Path
import shutil

from _publication_files import ensure_unlinked

# Folders every reader gets: the captured code, its history, the saved issues, and what was run.
SOURCES = ("source-snapshot*", "history*", "records*", "measurements*", "runs*")
PAGES = ("literature*", "guidance*")
ROLES = {
    # The challenger searches for itself: the author's notes and saved literature would steer it.
    "challenger": {"gets": (*SOURCES, "design/study-design.md"),
                   "withheld": ("notes*", "literature*", "review*", "checks*", "evidence*", "design/*", "bundle-plan.json", "progress.md")},
    # venue-selection.md records the verdict the author expects: the reviewer gets the venue's rules in guidance.md.
    "reviewer": {"gets": (*SOURCES, *PAGES, "review/paper-reviewed.md", "figures*"),
                 "withheld": ("notes*", "design*", "checks*", "evidence*", "review/*", "bundle-plan.json", "progress.md", "venue-selection.md")},
    # The verifier reaches each answer from the sources: no draft, no ledger, no earlier verdicts.
    "verifier": {"gets": (*SOURCES, *PAGES),
                 "withheld": ("notes*", "design*", "review*", "evidence*", "exported*", "reading-copy*", "bundle-plan.json", "progress.md",
                              "checks/claims-draft*", "checks/claim-verification*")},
}


def _long(path: Path) -> str:
    """A path Windows can copy past 260 characters (captured test fixtures nest deeply)."""
    text = str(path)
    return "\\\\?\\" + text if os.name == "nt" and not text.startswith("\\\\") else text


def _matches(name: str, patterns: tuple) -> bool:
    return any(fnmatch.fnmatch(name, pattern) or fnmatch.fnmatch(name.split("/")[0], pattern) for pattern in patterns)


def hand_over(root: Path, role: str, output_dir: Path, *, claims: str | None = None, include: list[str] | tuple = ()) -> dict:
    """Copy the role's files from root into a new folder; refuse what the role must not see."""
    ensure_unlinked(root)
    ensure_unlinked(output_dir)
    if role not in ROLES:
        raise ValueError("role must be challenger, reviewer or verifier")
    if not root.is_absolute() or not root.is_dir() or not output_dir.is_absolute():
        raise ValueError("Use an existing absolute root and an absolute new output directory")
    root = root.resolve()
    if output_dir.exists():
        raise FileExistsError(f"Hand-over folder already exists: {output_dir}")
    if (role == "verifier") != bool(claims):
        raise ValueError("A verifier needs --claims (the claims-to-verify file written by check-claims); no other role takes it")
    # The working draft and the ledger lead every reader; the reviewer reads the frozen copy instead.
    withheld, ledger = [*ROLES[role]["withheld"], "claims.json", "paper.*"], root / "claims.json"
    if ledger.is_file():
        named = json.loads(ledger.read_text(encoding="utf-8-sig")).get("manuscript")
        withheld += [named] if isinstance(named, str) else []
    gets = ROLES[role]["gets"]
    chosen = sorted(entry.name for entry in root.iterdir() if _matches(entry.name, gets))
    chosen += [name for name in gets if "/" in name and (root / name).is_file()]
    for name in [*([claims] if claims else []), *include]:
        relative = Path(name)
        if relative.is_absolute() or not relative.parts or ".." in relative.parts or not (root / relative).exists():
            raise ValueError(f"Name files relative to the root: {name}")
        name = relative.as_posix()
        if name != claims and _matches(name, tuple(withheld)) and not _matches(name, gets):
            raise ValueError(f"A {role} does not get {name}: it would lead the reading")
        if claims and name == claims and not fnmatch.fnmatch(relative.name, "claims-to-verify*.json"):
            raise ValueError("--claims names a claims-to-verify file written by check-claims, not a draft list")
        chosen.append(name)
    chosen = list(dict.fromkeys(chosen))
    output_dir.mkdir(parents=True)
    files = 0
    for name in chosen:
        source, target = root / name, output_dir / name
        ensure_unlinked(source)
        target.parent.mkdir(parents=True, exist_ok=True)
        if source.is_dir():
            shutil.copytree(_long(source), _long(target))
            files += sum(len(names) for _, _, names in os.walk(_long(target)))
        else:
            shutil.copyfile(_long(source), _long(target))
            files += 1
    tops = {name.split("/")[0] for name in chosen}
    left = sorted(entry.name for entry in root.iterdir() if entry.name not in tops and entry.resolve() != output_dir.resolve())
    return {"output_dir": str(output_dir.resolve()), "role": role, "copied": chosen, "file_count": files,
            "withheld_from_this_role": [name for name in left if _matches(name, tuple(withheld))],
            "not_copied": [name for name in left if not _matches(name, tuple(withheld))],
            "note": "Add a file from not_copied with --include when this reader needs it. Give the reader this folder only."}
