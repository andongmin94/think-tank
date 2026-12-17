"""Retain a repository's commit history as files an evidence ledger can cite.

History claims (what a commit changed, its message, its size, who co-authored
it, when a file first appeared) were the most frequent factual errors in
drafts written from ad-hoc `git log` output. This adapter writes one card per
commit and one history per followed path, so each such claim can be bound to
an exact line, and nothing has to be re-derived from memory.
"""

from datetime import datetime, timezone
import fnmatch
from pathlib import Path, PurePosixPath
import re
import tempfile

from _publication_files import ensure_unlinked
from _repository_snapshot import _git, _paths, _repository_url

# Excluded from size totals (still listed): lockfiles, generated and vendored files.
GENERATED = ("package-lock.json", "npm-shrinkwrap.json", "pnpm-lock.yaml", "yarn.lock", "bun.lock", "bun.lockb",
             "Cargo.lock", "poetry.lock", "uv.lock", "Pipfile.lock", "Gemfile.lock", "composer.lock", "go.sum",
             "*.min.js", "*.min.css", "*.map", "*.snap", "dist/*", "build/*", "vendor/*", "node_modules/*")
RECORD, FIELD = "\x1e", "\x1f"
CARD_FORMAT = RECORD + FIELD.join(["%H", "%P", "%an", "%aI", "%cI", "%(trailers:only,unfold)", "%B"]) + FIELD


def _generated(path: str) -> bool:
    name = PurePosixPath(path).name
    return any(fnmatch.fnmatch(name, pattern) or fnmatch.fnmatch(path, pattern) or
               ("/" in pattern and fnmatch.fnmatch(path, "*/" + pattern)) for pattern in GENERATED)


def _non_english(text: str) -> bool:
    """A fifth of the words in another script: a name in an English message is not, Korean around English identifiers is."""
    words = [word for word in text.split() if any(character.isalpha() for character in word)]
    foreign = sum(any(ord(character) > 0x2FF and character.isalpha() for character in word) for word in words)
    return foreign > 0 and foreign * 5 >= len(words)


def _parse_log(raw: str) -> list[dict]:
    commits = []
    for record in raw.split(RECORD)[1:]:
        fields = record.split(FIELD)
        sha, parents, author, authored, committed, trailers, message, numstat = fields[:8]
        rows = []
        for line in numstat.strip("\n").splitlines():
            parts = line.split("\t")
            if len(parts) != 3:
                continue
            added, deleted, path = parts
            binary = added == "-"
            rows.append({"path": path, "added": None if binary else int(added),
                         "deleted": None if binary else int(deleted), "generated": _generated(path)})
        counted = [r for r in rows if not r["generated"] and r["added"] is not None]
        commits.append({
            "sha": sha, "parents": parents.split(), "author": author, "authored_at": authored,
            "committed_at": committed, "message": message.rstrip("\n"),
            "subject": message.split("\n", 1)[0], "trailers": [t for t in trailers.strip().splitlines() if t.strip()],
            "co_authors": [t.split(":", 1)[1].strip() for t in trailers.splitlines()
                           if t.lower().startswith("co-authored-by:")],
            "message_non_english": _non_english(message), "files": rows,
            "added": sum(r["added"] for r in counted), "deleted": sum(r["deleted"] for r in counted),
            "excluded_files": [r["path"] for r in rows if r["generated"]],
        })
    return commits


def _card(commit: dict) -> str:
    lines = [f"commit {commit['sha']}", "parents " + (" ".join(commit["parents"]) or "(root)"),
             f"author {commit['author']}", f"authored {commit['authored_at']}", f"committed {commit['committed_at']}",
             "message-language " + ("non-English: keep the original beside a literal translation" if commit["message_non_english"] else "English"),
             "trailers" + ("" if commit["trailers"] else " (none)")]
    lines += ["  " + trailer for trailer in commit["trailers"]]
    lines += ["message:"] + commit["message"].split("\n") + ["end-message", "numstat (added, deleted, path):"]
    if len(commit["parents"]) > 1:
        lines.append("  (merge commit: no first-parent diff listed)")
    for row in commit["files"]:
        added = "-" if row["added"] is None else row["added"]
        deleted = "-" if row["deleted"] is None else row["deleted"]
        lines.append(f"  {added}\t{deleted}\t{row['path']}" + ("\t(generated/lockfile, excluded from total)" if row["generated"] else ""))
    lines.append(f"total excluding generated/lockfiles: +{commit['added']} -{commit['deleted']} "
                 f"net {commit['added'] - commit['deleted']:+d}")
    return "\n".join(lines) + "\n"


def capture_history(url: str, output_dir: Path, *, ref: str | None = None, follow: list[str] | None = None) -> dict:
    """Clone the full history (no checkout, no hooks) and write commit cards and path histories."""
    normalized = _repository_url(url)
    followed = _paths(follow) if follow else []
    if ref is not None and (not isinstance(ref, str) or not ref or ref.startswith("-")):
        raise ValueError("ref must be a branch, tag or full 40-character commit SHA")
    if not output_dir.is_absolute():
        raise ValueError("History output must be an absolute new directory")
    ensure_unlinked(output_dir)
    if output_dir.exists():
        raise FileExistsError(f"History output already exists: {output_dir}")
    with tempfile.TemporaryDirectory(prefix="think-tank-history-") as temporary:
        temporary = Path(temporary)
        hooks = temporary / "empty-hooks"
        hooks.mkdir()
        clone = temporary / "repository.git"
        _git(["clone", "--quiet", "--bare", "--no-recurse-submodules", f"--template={hooks}",
              "--", normalized, str(clone)], cwd=temporary, hooks=hooks, timeout=600)
        revision = "HEAD"
        if ref is not None:
            if re.fullmatch(r"[0-9a-fA-F]{40}", ref):
                revision = ref.lower()
            else:
                _git(["check-ref-format", "refs/heads/" + ref], cwd=temporary, hooks=hooks)
                names = _git(["for-each-ref", "--format=%(refname)", "refs/heads", "refs/tags"],
                             cwd=clone, hooks=hooks).decode("utf-8", "replace").splitlines()
                revision = next((n for n in ("refs/heads/" + ref, "refs/tags/" + ref) if n in names), None)
                if revision is None:
                    raise ValueError(f"No branch or tag named {ref}")
        head = _git(["rev-parse", "--verify", revision + "^{commit}"], cwd=clone, hooks=hooks).decode("ascii").strip()
        # A released line that was replaced is often missing from the default branch.
        off_line = [name.removeprefix("refs/tags/") for name in _git(
            ["for-each-ref", "--sort=creatordate", "--format=%(refname)", "--no-merged", head, "refs/tags"],
            cwd=clone, hooks=hooks).decode("utf-8", "replace").splitlines()]
        raw = _git(["-c", "core.quotepath=false", "log", "--topo-order", "--numstat", "--no-renames",
                    "--format=" + CARD_FORMAT, head], cwd=clone, hooks=hooks, timeout=600).decode("utf-8", "replace")
        commits = _parse_log(raw)
        histories = []
        for path in followed:
            rows = _git(["-c", "core.quotepath=false", "log", "--follow", "--topo-order", "--name-only",
                         "--format=" + RECORD + "%H" + FIELD + "%aI" + FIELD + "%s" + FIELD, head, "--", path],
                        cwd=clone, hooks=hooks, timeout=600).decode("utf-8", "replace")
            entries = []
            for record in rows.split(RECORD)[1:]:
                sha, date, subject, names = record.split(FIELD)
                name = (names.strip().splitlines() or [path])[-1]
                try:
                    data = _git(["show", f"{sha}:{name}"], cwd=clone, hooks=hooks)
                    count = len(data.decode("utf-8", "replace").splitlines())
                except ValueError:
                    count = None  # deleted at this commit
                entries.append({"sha": sha, "date": date, "path_at_commit": name, "lines": count, "subject": subject})
            histories.append({"path": path, "commits": entries})

    from research_workspace import _manifest, _write
    output_dir.mkdir(parents=True, exist_ok=False)
    (output_dir / "commits").mkdir()
    for commit in commits:
        with (output_dir / "commits" / (commit["sha"] + ".txt")).open("x", encoding="utf-8", newline="\n") as stream:
            stream.write(_card(commit))
    with (output_dir / "log.txt").open("x", encoding="utf-8", newline="\n") as stream:
        stream.write("# sha parents authored co-authors subject (topological order, newest first)\n")
        for commit in commits:
            stream.write(f"{commit['sha'][:12]} {','.join(p[:12] for p in commit['parents']) or '-'} "
                         f"{commit['authored_at'][:10]} co-authors={len(commit['co_authors'])} "
                         f"{'[non-English message] ' if commit['message_non_english'] else ''}{commit['subject']}\n")
    if histories:
        (output_dir / "paths").mkdir()
    for history in histories:
        name = re.sub(r"[^A-Za-z0-9._-]+", "_", history["path"]) + ".txt"
        with (output_dir / "paths" / name).open("x", encoding="utf-8", newline="\n") as stream:
            stream.write(f"# git log --follow -- {history['path']} (newest first; first line count is the file's size at that commit)\n")
            for entry in history["commits"]:
                lines = "deleted" if entry["lines"] is None else f"{entry['lines']} lines"
                stream.write(f"{entry['sha'][:12]} {entry['date'][:10]} {lines} {entry['path_at_commit']} | {entry['subject']}\n")
            first = history["commits"][-1] if history["commits"] else None
            stream.write(f"first commit in this history: {first['sha'] if first else 'none'}\n")
    co_authors = {}
    for commit in commits:
        for name in commit["co_authors"]:
            co_authors[name] = co_authors.get(name, 0) + 1
    per_path = {}
    for history in histories:
        shas = {entry["sha"] for entry in history["commits"]}
        trailer_commits = [c for c in commits if c["sha"] in shas and c["co_authors"]]
        per_path[history["path"]] = {"commits": len(shas), "with_co_author": len(trailer_commits)}
    report = {
        "format_version": 1, "repository_url": normalized, "requested_ref": ref, "head_sha": head,
        "retrieved_at": datetime.now(timezone.utc).isoformat(), "commit_count": len(commits), "tags_outside_this_history": off_line,
        "non_english_messages": sum(c["message_non_english"] for c in commits),
        "co_author_trailers": {"commits_with_any": sum(bool(c["co_authors"]) for c in commits), "by_name": co_authors,
                               "per_followed_path": per_path},
        "generated_patterns": list(GENERATED), "followed_paths": followed, "project_code_executed": False,
        "scope": ("Full commit history reachable from head_sha, read with git log (topological order, no rename "
                  "detection in numstat; --follow per followed path). Sizes exclude generated_patterns. Cards record "
                  "what Git stores; they do not establish why a change was made or whether a message is accurate."),
    }
    _write(output_dir / "history.json", report)
    _manifest(output_dir)
    return {"output_dir": str(output_dir), **{k: report[k] for k in ("head_sha", "commit_count", "tags_outside_this_history", "non_english_messages")},
            "co_author_commits": report["co_author_trailers"]["commits_with_any"]}
