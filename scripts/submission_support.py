"""Local coauthor, review-response and submission-file preparation.

These commands use supplied facts and text. They do not certify author consent,
evaluate scientific merit, contact anyone, or submit a manuscript.
"""

import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path, PurePosixPath, PureWindowsPath
import re
import shutil
import sys
import tarfile
import zipfile
import xml.etree.ElementTree as ET

from _publication_files import digest_file, ensure_unlinked
from _publication_text import mask_code, section_headers
from _author_profile import normalize_profile, profile_completeness
from _publication_venues import PREPARED_MANUSCRIPTS, VENUES


BIO_HEADINGS = {"author biography", "author biographies", "about the author", "about the authors"}
AUTHOR_START = "<!-- think-tank:authors:start -->"
AUTHOR_END = "<!-- think-tank:authors:end -->"
DECLARATIONS = ("originality", "rights", "author_approval", "funding", "conflicts", "ai_disclosure")
DOCX_REVISION_TAGS = {"ins", "del", "moveFrom", "moveTo", "rPrChange", "pPrChange", "sectPrChange",
                      "tblPrChange", "tblPrExChange", "tblGridChange", "trPrChange", "tcPrChange",
                      "cellIns", "cellDel", "cellMerge"}


def _text(value, label, *, required=False):
    if not isinstance(value, str) or any(ord(c) < 32 and c not in "\n\r\t" or ord(c) == 127 for c in value):
        raise ValueError(label + " must be text without prohibited controls")
    result = value.strip()
    if required and not result:
        raise ValueError(label + " must not be empty")
    return result


def _read(path):
    ensure_unlinked(path)
    return path.read_text(encoding="utf-8-sig")


def _json(path):
    value = json.loads(_read(path))
    if not isinstance(value, dict):
        raise ValueError("Input must be a JSON object")
    return value


def _write(path, value):
    ensure_unlinked(path)
    with path.open("x", encoding="utf-8", newline="\n") as stream:
        stream.write(json.dumps(value, ensure_ascii=False, indent=2) + "\n" if isinstance(value, (dict, list)) else value)


def _new_output(path):
    ensure_unlinked(path)
    path.mkdir(parents=True, exist_ok=False)
    return path.resolve()


def _manifest(folder):
    _write(folder / "manifest.json", {
        "algorithm": "SHA-256", "scope": "Generated preparation files, excluding this manifest.",
        "files": [{"path": path.relative_to(folder).as_posix(), "bytes": path.stat().st_size,
                   "sha256": digest_file(path)} for path in sorted(folder.rglob("*")) if path.is_file()]})


def _sections(markdown):
    return section_headers(markdown)


def _without_biographies(markdown):
    matches = list(re.finditer(r"(?m)^ {0,3}(#{1,2})[ \t]+(.+?)[ \t]*#*[ \t]*$", mask_code(markdown)))
    removals = [(match.start(), matches[index + 1].start() if index + 1 < len(matches) else len(markdown))
                for index, match in enumerate(matches) if match[1] == "##" and match[2].strip().casefold() in BIO_HEADINGS]
    for start, end in reversed(removals):
        markdown = markdown[:start] + markdown[end:]
    return markdown


def _without_author_block(preamble):
    """Replace only our explicitly delimited slot, never arbitrary front matter."""
    protected = mask_code(preamble)
    starts = list(re.finditer(r"(?m)^" + re.escape(AUTHOR_START) + r"[ \t]*\r?$", protected))
    ends = list(re.finditer(r"(?m)^" + re.escape(AUTHOR_END) + r"[ \t]*\r?$", protected))
    if not starts and not ends:
        if preamble.strip():
            raise ValueError("Ambiguous pre-Abstract content: preserve this prose, or explicitly mark only the intended byline with <!-- think-tank:authors:start --> and <!-- think-tank:authors:end --> in a new manuscript copy")
        return preamble
    if len(starts) != 1 or len(ends) != 1 or starts[0].start() >= ends[0].start():
        raise ValueError("Author block requires exactly one ordered start/end marker pair")
    return preamble[:starts[0].start()] + preamble[ends[0].end():]


def prepare_authors(profile, manuscript, output_dir, *, anonymous=False):
    ensure_unlinked(profile)
    ensure_unlinked(manuscript)
    profile_sha, manuscript_sha = digest_file(profile), digest_file(manuscript)
    normalized = normalize_profile(_json(profile))
    source = _read(manuscript)
    title = re.match(r"\A# [^\r\n]+(?:\r?\n|\Z)", source)
    abstract = next((x for x in _sections(source) if x[1].strip().casefold() == "abstract"), None)
    if not title or not abstract or abstract.start() <= title.end():
        raise ValueError("Manuscript requires a leading title and a separate Abstract section")
    if any(section.start() < abstract.start() for section in _sections(source)):
        raise ValueError("Only the dedicated byline slot may precede Abstract; preserve other sections explicitly")
    preamble = _without_author_block(source[title.end():abstract.start()]).strip()
    # Unmarked prose is retained. Only explicit author markers may be replaced.
    bylines, biographies, details, missing = [], [], ["# Supplied author details", ""], []
    sensitive = set()
    for entry in normalized["authors"]:
        identifier, author = entry["id"], entry["author"]
        name = author.get("display_name")
        if not name:
            missing.append(identifier + ": display_name")
        else:
            fields = [name]
            for key in ("affiliation", "department", "city", "country"):
                if author.get(key):
                    fields.append(author[key])
            if author.get("orcid"):
                fields.append("ORCID " + author["orcid"])
            if author.get("email"):
                fields.append(author["email"])
            bylines.append(" | ".join(fields))
        details.extend(["## " + (name or identifier), "",
                        "Corresponding author: " + ("yes (supplied selection)" if normalized["corresponding_author"] == identifier else "no"), ""])
        for key in ("affiliation", "department", "city", "country", "email", "orcid", "biography"):
            if author.get(key):
                details.extend([key.replace("_", " ").capitalize() + ": " + author[key], ""])
        details.extend(["Contributions (supplied): " + (", ".join(entry["contributions"]) or "not supplied"), ""])
        if name and author.get("biography"):
            biographies.append(name + ". " + author["biography"])
        sensitive.update(author[key] for key in ("display_name", "email", "orcid", "affiliation") if author.get(key))
    if normalized["corresponding_author"] is None:
        missing.append("corresponding author selection")
    for key in ("funding", "conflicts"):
        details.extend([key.capitalize() + " (supplied): " + (normalized[key] if normalized[key] else "not supplied"), ""])
        if not normalized[key]:
            missing.append(key + " declaration")
    completeness = profile_completeness(normalized)
    missing.extend(entry["id"] + ": " + field for entry in completeness for field in entry["missing_fields"]
                   if not (field == "display_name" and entry["id"] + ": display_name" in missing))
    body = _without_biographies(source[abstract.start():])
    authored = source[:title.end()].rstrip() + "\n\n" + AUTHOR_START + "\n\n" + "\n\n".join(bylines) + "\n\n" + AUTHOR_END + "\n\n" + (preamble + "\n\n" if preamble else "") + body
    if biographies:
        authored = authored.rstrip() + "\n\n## Author biographies\n\n" + "\n\n".join(biographies) + "\n"
    report = {"mode": "explicit_author_preparation", "source_profile_sha256": profile_sha,
              "source_manuscript_sha256": manuscript_sha, "missing_supplied_fields": missing,
              "author_confirmation_required": True, "author_approval_inferred": False,
              "actual_submission_performed": False, "anonymous_requested": anonymous,
              "authors": completeness, "unmarked_pre_abstract_content_preserved": bool(preamble)}
    folder = _new_output(output_dir)
    _write(folder / "manuscript.md", authored)
    _write(folder / "authors.json", normalized)
    _write(folder / "author-details.md", "\n".join(details) + "\nAll facts and selections require actual author confirmation.\n")
    if anonymous:
        blinded = source[:title.end()].rstrip() + "\n\n" + (preamble + "\n\n" if preamble else "") + body
        _write(folder / "anonymous.md", blinded)
        report["anonymous_check"] = {
            "residual_matches": sorted(value for value in sensitive if value.casefold() in blinded.casefold()),
            "scope": "Only explicitly marked author blocks and dedicated biography sections removed. Unmarked front matter, self-citations, links, acknowledgments, images and metadata require manual review. No DOCX/PDF metadata was scrubbed.",
            "fully_anonymized_claimed": False}
    _write(folder / "report.json", report)
    _manifest(folder)
    if digest_file(profile) != profile_sha or digest_file(manuscript) != manuscript_sha:
        raise ValueError("Inputs changed during author preparation")
    return {"output_dir": str(folder), **report}


def prepare_responses(comments, before, after, output_dir):
    for path in (comments, before, after):
        ensure_unlinked(path)
    original_sha, revised_sha, comments_sha = digest_file(before), digest_file(after), digest_file(comments)
    original = _read(before)
    revised = _read(after)
    value = _json(comments)
    if not isinstance(value.get("comments"), list) or not value["comments"]:
        raise ValueError("A non-empty comments list is required")
    sections = list(re.finditer(r"(?m)^ {0,3}(#{1,6})[ \t]+(.+?)[ \t]*#*[ \t]*$", mask_code(revised)))
    identifiers, rows, letter = set(), [], ["# Response to reviewer comments", "", "Draft from supplied comments and responses; author confirmation remains required.", ""]
    for entry in value["comments"]:
        if not isinstance(entry, dict):
            raise ValueError("Each comment must be an object")
        identifier = _text(entry.get("id"), "comment id", required=True)
        if identifier in identifiers:
            raise ValueError("Comment ids must be unique")
        identifiers.add(identifier)
        comment = _text(entry.get("comment"), "comment", required=True)
        status = entry.get("status", "pending")
        if status not in {"pending", "addressed", "not_changed"}:
            raise ValueError("Comment status must be pending, addressed or not_changed")
        response = _text(entry.get("response", ""), "response")
        changes = entry.get("changes", [])
        if not isinstance(changes, list):
            raise ValueError("changes must be a list")
        anchors = []
        for change in changes:
            if not isinstance(change, dict):
                raise ValueError("Each change must contain a literal quote")
            quote = _text(change.get("quote"), "change quote", required=True)
            section = _text(change.get("section", ""), "change section")
            found = quote in revised
            if section:
                found = False
                for index, heading in enumerate(sections):
                    if heading[2].strip().casefold() != section.casefold():
                        continue
                    end = next((following.start() for following in sections[index + 1:]
                                if len(following[1]) <= len(heading[1])), len(revised))
                    if quote in revised[heading.end():end]:
                        found = True
                        break
            anchors.append({"quote": quote, "section": section, "present_in_revised_manuscript": found,
                            "also_present_in_previous_manuscript": quote in original})
        issues = []
        if any(not anchor["present_in_revised_manuscript"] for anchor in anchors):
            issues.append("A supplied change quote is absent from the specified revised text")
        if status == "addressed" and (not response or not anchors):
            issues.append("Addressed status lacks a supplied response or change anchor")
        if status == "not_changed" and not response:
            issues.append("Not-changed status requires an explanation of why the request was not implemented")
        if status == "addressed" and anchors and all(anchor["also_present_in_previous_manuscript"] for anchor in anchors):
            issues.append("All supplied quotes already occurred in the previous manuscript; inspect the actual revision diff")
        row = {"id": identifier, "comment": comment, "supplied_status": status, "response": response,
               "changes": anchors, "issues": issues,
               "response_preparation_complete": status != "pending" and bool(response) and not issues,
               "addressed_status_is_self_reported": True, "scientific_resolution_verified": False}
        rows.append(row)
        letter.extend(["## " + identifier, "", "Reviewer comment:", "", "> " + comment.replace("\n", "\n> "), "",
                       "Supplied status: " + status, "", "Response:", "", response or "Response pending.", ""])
        for anchor in anchors:
            letter.extend(["Change location: " + (anchor["section"] or "unspecified section"), "",
                           "> " + anchor["quote"].replace("\n", "\n> "), "",
                           "Literal presence: " + ("found" if anchor["present_in_revised_manuscript"] else "NOT FOUND"), ""])
        if issues:
            letter.extend(["Preparation issues: " + "; ".join(issues), ""])
    all_anchors = [anchor for row in rows for anchor in row["changes"]]
    incomplete = sum(not row["response_preparation_complete"] for row in rows)
    summary = {"comment_count": len(rows), "pending_comment_count": sum(row["supplied_status"] == "pending" for row in rows),
               "incomplete_response_count": incomplete, "change_anchor_count": len(all_anchors),
               "missing_change_anchor_count": sum(not anchor["present_in_revised_manuscript"] for anchor in all_anchors),
               "response_draft_complete": incomplete == 0}
    letter[4:4] = ["Preparation summary: " + str(len(rows)) + " comments; " + str(incomplete) + " incomplete responses. This is not scientific resolution or author approval.", ""]
    report = {"mode": "supplied_review_response_preparation", "comments_sha256": comments_sha,
              "before_sha256": original_sha, "after_sha256": revised_sha, "comments": rows,
              "summary": summary,
              "all_change_anchors_present": all(anchor["present_in_revised_manuscript"] for anchor in all_anchors) if all_anchors else None,
              "author_confirmation_required": True, "scientific_resolution_verified": False,
              "actual_submission_performed": False}
    folder = _new_output(output_dir)
    _write(folder / "response-letter.md", "\n".join(letter))
    _write(folder / "report.json", report)
    _manifest(folder)
    if (digest_file(before), digest_file(after), digest_file(comments)) != (original_sha, revised_sha, comments_sha):
        raise ValueError("Inputs changed during response preparation")
    return {"output_dir": str(folder), **report}


def _inside_file(root, raw):
    if not isinstance(raw, str) or not raw or "\\" in raw or ":" in raw:
        raise ValueError("Bundle paths must be relative forward-slash paths")
    relative = PurePosixPath(raw)
    if relative.is_absolute() or PureWindowsPath(raw).drive or any(x in {"", ".", ".."} for x in raw.split("/")):
        raise ValueError("Bundle paths must stay inside the selected root")
    path = root.joinpath(*relative.parts)
    ensure_unlinked(path)
    if not path.is_file() or not path.resolve().is_relative_to(root):
        raise ValueError("Bundle input file is missing or outside root")
    return path


def record_conversion(root, inputs, output, output_dir):
    """Snapshot host-declared conversion files, without executing a converter."""
    ensure_unlinked(root)
    root = root.resolve(strict=True)
    if not root.is_dir() or not isinstance(inputs, list) or not inputs:
        raise ValueError("Conversion requires a source root and explicit non-empty inputs")
    paths = [_inside_file(root, name) for name in [*inputs, output]]
    names = [path.relative_to(root).as_posix() for path in paths]
    if len({name.casefold() for name in names}) != len(names):
        raise ValueError("Conversion inputs and output must be distinct files")
    if paths[-1].suffix.casefold() not in {".docx", ".pdf"}:
        raise ValueError("Conversion output must be a prepared DOCX or PDF")
    records = [{"path": name, "bytes": path.stat().st_size, "sha256": digest_file(path)}
               for name, path in zip(names, paths, strict=True)]
    report = {"mode": "host_prepared_conversion", "created_at_utc": datetime.now(timezone.utc).isoformat(),
              "inputs": records[:-1], "output": records[-1], "conversion_executed_by_tool": False,
              "scope": "Byte snapshot after host conversion. Input selection and the conversion relationship are host-declared, not independently verified. No layout, scientific or author approval is implied."}
    if any(digest_file(path) != record["sha256"] for path, record in zip(paths, records, strict=True)):
        raise ValueError("A conversion file changed while recording its hash")
    folder = _new_output(output_dir)
    _write(folder / "conversion.json", report)
    _manifest(folder)
    return {"output_dir": str(folder), **report}


def _conversion_gaps(selections, outputs):
    """Compare saved host conversion snapshots only with allowlisted files."""
    selected = {row["path"]: row["sha256"] for row in selections}
    output_paths = {row["path"] for row in outputs}
    required_inputs = {row["path"] for row in selections
                       if row["role"] in {"manuscript", "bibliography", "latex_source", "figure", "conversion_input"}
                       and row["path"] not in output_paths}
    records, gaps = [], []
    for row in selections:
        if row["role"] != "conversion_record":
            continue
        label = "Conversion record " + row["path"]
        try:
            record = _json(row["source"])
            inputs, output = record.get("inputs"), record.get("output")
            if record.get("mode") != "host_prepared_conversion" or not isinstance(inputs, list) or not inputs:
                raise ValueError("Invalid conversion inputs")
            files = [*inputs, output]
            if any(not isinstance(item, dict) or not isinstance(item.get("path"), str) or not item["path"] or
                   not isinstance(item.get("sha256"), str) or not re.fullmatch(r"[0-9a-f]{64}", item["sha256"])
                   for item in files):
                raise ValueError("Invalid conversion binding")
            if len({item["path"].casefold() for item in files}) != len(files):
                raise ValueError("Duplicate conversion paths")
        except ValueError:
            gaps.append(label + ": invalid record; regenerate the output and use record-conversion")
            continue
        records.append((label, inputs, output))
    for output in outputs:
        matching = [(label, inputs, saved) for label, inputs, saved in records if saved["path"] == output["path"]]
        if len(matching) != 1:
            gaps.append(f"Prepared output {output['path']}: select exactly one conversion_record for these inputs and output")
            continue
        label, inputs, saved = matching[0]
        for item in [*inputs, saved]:
            path = item["path"]
            if path not in selected:
                gaps.append(f"{label}: conversion file {path} is not selected; include the exact input/output bytes")
            elif selected[path] != item["sha256"]:
                gaps.append(f"{label}: {path} changed; regenerate {output['path']} and record the conversion again")
        for path in sorted(required_inputs - {item["path"] for item in inputs}):
            gaps.append(f"{label}: selected input {path} is not bound; regenerate {output['path']} with all inputs recorded")
    return gaps


def _declaration_status(declarations, confirmations, selections):
    """Check the scope of explicitly supplied human records, never infer consent."""
    if not isinstance(confirmations, dict) or set(confirmations) - set(DECLARATIONS):
        raise ValueError("confirmations must map supported declaration names to explicit records")
    expected_files = {row["path"]: row["sha256"] for row in selections}
    statuses = {}
    for name in DECLARATIONS:
        text, record = declarations.get(name), confirmations.get(name)
        reasons = []
        if not text:
            reasons.append("Declaration text is not supplied")
        if not isinstance(record, dict):
            reasons.append("Explicit human confirmation is not supplied")
        else:
            if record.get("confirmed") is not True or not isinstance(record.get("confirmed_by"), str) or not record["confirmed_by"].strip():
                reasons.append("Confirmation must explicitly identify the actual confirming person")
            try:
                date = datetime.fromisoformat(record.get("confirmed_at", "").replace("Z", "+00:00"))
                if date.tzinfo is None:
                    raise ValueError("missing timezone")
            except (ValueError, TypeError, AttributeError):
                reasons.append("Confirmation requires an ISO timestamp including timezone")
            expected_text = hashlib.sha256(text.encode("utf-8")).hexdigest() if text else None
            if record.get("declaration_sha256") != expected_text:
                reasons.append("Confirmation is not bound to this exact declaration text")
            files = record.get("files")
            if not isinstance(files, list) or any(not isinstance(item, dict) or not isinstance(item.get("path"), str) or not isinstance(item.get("sha256"), str) for item in files):
                reasons.append("Confirmation must bind every exact selected file")
            elif len(files) != len(expected_files) or {item["path"]: item["sha256"] for item in files} != expected_files:
                reasons.append("Confirmation file bindings are missing, stale or differ from the selected files")
        statuses[name] = {"status": "explicit_confirmation_recorded" if not reasons else "pending", "reasons": reasons,
                          "human_record_independently_verified": False}
    return statuses


def _dismissed_sentences(selections):
    """Sentences the selected evidence report records as not factual, with the reason."""
    found = {}
    for row in selections:
        if row["role"] == "evidence" and row["source"].suffix.casefold() == ".json":
            try:
                listed = _json(row["source"]).get("not_factual")
            except ValueError:
                continue  # _evidence_gaps reports the unreadable file.
            found.update({item["sentence"]: str(item.get("reason", "")) for item in
                          (listed if isinstance(listed, list) else [])
                          if isinstance(item, dict) and isinstance(item.get("sentence"), str)})
    return found


def _doubtful_dismissals(selections):
    """Dismissals that the selected evidence report could not tell from a fact, with the doubt."""
    found = {}
    for row in selections:
        if row["role"] == "evidence" and row["source"].suffix.casefold() == ".json":
            try:
                listed = _json(row["source"]).get("doubtful_dismissals")
            except ValueError:
                continue
            found.update({item["sentence"]: f"{item.get('reason', '')}; {item.get('doubt', '')}" for item in
                          (listed if isinstance(listed, list) else [])
                          if isinstance(item, dict) and isinstance(item.get("sentence"), str)})
    return found


def _evidence_gaps(selections):
    """Carry saved JSON evidence results forward; do not rerun source inspection."""
    reports = [row for row in selections if row["role"] == "evidence" and row["source"].suffix.casefold() == ".json"]
    if not reports:
        return []  # Authored prose notes do not claim machine-checked bindings.
    manuscripts = [row for row in selections if row["role"] == "manuscript"]
    selected = {row["path"]: row["sha256"] for row in selections}
    unmatched_ledgers = {row["path"]: row["sha256"] for row in selections if row["role"] == "claim_ledger"}
    ledger_hashes = set()
    gaps = []
    for row in reports:
        label = "Evidence report " + row["path"]
        try:
            report = _json(row["source"])
        except ValueError:
            gaps.append(label + ": unreadable JSON report; retain and review the original")
            continue
        if len(manuscripts) != 1 or report.get("manuscript_sha256") != manuscripts[0]["sha256"]:
            gaps.append(label + ": does not bind the single selected manuscript; rerun evidence for these bytes")
        ledger_path, ledger_hash = report.get("ledger_path"), report.get("ledger_sha256")
        if isinstance(ledger_hash, str):
            ledger_hashes.add(ledger_hash)
        if isinstance(ledger_path, str) and ledger_path in selected:
            unmatched_ledgers.pop(ledger_path, None)
            if selected[ledger_path] != ledger_hash:
                gaps.append(f"{label}: selected claim ledger {ledger_path} differs from the checked ledger")
        claims = report.get("claims")
        if (not isinstance(claims, list) or not claims or
                any(not isinstance(claim, dict) or not isinstance(claim.get("id"), str) or not claim["id"] or
                    type(claim.get("bindings_match")) is not bool or not isinstance(claim.get("issues"), list)
                    for claim in claims)):
            gaps.append(label + ": missing or invalid claim results; supply research_workspace evidence.json")
            continue
        loose = report.get("unbound_factual_sentences")
        if isinstance(loose, list) and loose:
            gaps.append(f"{label}: {len(loose)} factual sentence(s) neither bound, cut nor recorded as not_factual: "
                        + " | ".join(str(sentence)[:100] for sentence in loose[:10]))
        excerpts = report.get("unmatched_excerpts")
        if isinstance(excerpts, list) and excerpts:
            gaps.append(f"{label}: {len(excerpts)} code excerpt(s) differ from the cited sources: "
                        + " | ".join(str(row.get("excerpt") if isinstance(row, dict) else row)[:100] for row in excerpts[:10]))
        failed = [claim["id"] for claim in claims if not claim["bindings_match"] or claim["issues"]]
        if failed:
            gaps.append(label + ": unresolved claim bindings: " + ", ".join(failed))
        elif report.get("bindings_match") is not True:
            gaps.append(label + ": overall bindings are not reported as matching")
        for claim in claims:
            sources = claim.get("sources")
            if not isinstance(sources, list) or any(not isinstance(s, dict) or not isinstance(s.get("path"), str) for s in sources):
                gaps.append(f"{label}: invalid source witnesses for {claim['id']}")
                continue
            for source in sources:
                path = source["path"]
                if path in selected and selected[path] != source.get("observed_sha256"):
                    gaps.append(f"{label}: {claim['id']} does not bind the selected source bytes for {path}")
    for path, sha in unmatched_ledgers.items():
        if sha not in ledger_hashes:
            gaps.append(f"No selected evidence report binds the selected claim ledger {path}")
    return list(dict.fromkeys(gaps))


def _manuscript_text(selections):
    """Flat text of the selected text manuscripts, or None when there is none to read."""
    rows = [row for row in selections if row["role"] == "manuscript"
            and row["source"].suffix.casefold() in {".md", ".markdown", ".tex"}]
    if not rows:
        return None
    return " ".join(re.sub(r"\s+", " ", row["source"].read_text(encoding="utf-8-sig", errors="replace")) for row in rows)


REVIEW_VERDICTS = {"accept", "minor_revision", "major_revision", "reject"}


def _review_findings(selections):
    """What the independent review left open (references/research-and-review.md).

    An essential defect closes when a resolution names the text that fixes it
    and that text is in the manuscript, or names the text that was cut and it is
    gone. The author records the resolution, so each one closed this way is
    still shown to the person.
    """
    reviews, resolutions, gaps, notes = [], {}, [], []
    for row in selections:
        if row["role"] != "review" or row["source"].suffix.casefold() != ".json":
            continue
        try:
            value = json.loads(row["source"].read_text(encoding="utf-8-sig"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            gaps.append(f"Review {row['path']}: unreadable JSON")
            continue
        if isinstance(value, dict) and ("publication_recommendation" in value or "essential_defects" in value):
            reviews.append((row["path"], value))
        elif isinstance(value, list):
            for item in value:
                if not isinstance(item, dict) or not isinstance(item.get("finding"), str):
                    gaps.append(f"Review {row['path']}: each resolution needs a finding id")
                    continue
                source = item.get("review") if isinstance(item.get("review"), str) else None
                resolutions[(source, item["finding"])] = item
    if not reviews:
        return {"open": [*gaps, "Independent review not selected: add review/review.json"], "notes": notes}
    text = _manuscript_text(selections)
    for path, review in reviews:
        defects = review.get("essential_defects")
        verdict = review.get("publication_recommendation")
        if not isinstance(verdict, str) or verdict not in REVIEW_VERDICTS or not isinstance(defects, list):
            gaps.append(f"Review {path}: needs publication_recommendation ({', '.join(sorted(REVIEW_VERDICTS))}) "
                        "and an essential_defects list")
            continue
        if verdict in {"major_revision", "reject"} and not defects:
            gaps.append(f"Review {path}: recommends {verdict} but names no essential defect; have the reviewer name it")
        for number, defect in enumerate(defects, start=1):
            found = defect if isinstance(defect, dict) else {}
            identifier = str(found.get("id") or f"E{number}")
            summary = next((str(found[key]) for key in ("defect", "problem", "finding") if found.get(key)), str(defect))[:200]
            item = resolutions.get((path, identifier)) or (resolutions.get((None, identifier)) if len(reviews) == 1 else None) or {}
            quote = re.sub(r"\s+", " ", item["quote"]).strip() if isinstance(item.get("quote"), str) else ""
            status = item.get("status") if isinstance(item.get("status"), str) else None
            if quote and status == "fixed" and len(quote.split()) < 4:
                gaps.append(f"Review {path}: essential defect {identifier}: quote the whole sentence, not {quote!r}: {summary}")
            elif not quote or text is None or status not in {"fixed", "cut"}:
                gaps.append(f"Review {path}: essential defect {identifier} open: {summary}")
            elif (quote in text) is not (status == "fixed"):
                gaps.append(f"Review {path}: essential defect {identifier} is marked {status}, but its quote is "
                            + ("not in" if status == "fixed" else "still in") + f" the manuscript: {summary}")
            else:
                notes.append(f"Review {path}: the author marked essential defect {identifier} {status}; "
                             f"no reviewer has confirmed it: {summary}")
    path, review = reviews[-1]
    verdict = review.get("publication_recommendation")
    if verdict == "reject":
        gaps.append(f"Review {path}: the last review recommends reject")
    elif verdict == "major_revision":
        notes.append(f"Review {path}: the last review recommends major_revision; the revision has not been reviewed again")
    return {"open": gaps, "notes": notes}


SEARCH_ANGLES = {"problem", "result", "mechanism"}


def _filled(value, *names):
    return isinstance(value, dict) and all(isinstance(value.get(n), str) and value[n].strip() for n in names)


def _design_findings(selections):
    """Whether the design was really challenged and answered (references/study-design.md).

    The last challenge counts. It has to show its searches, the closest work and
    a verdict, name the design it read by hash, and have an answer to each
    point: changed (the quote is in the design), cut (the quote was in the
    challenged design and is gone), disputed or no_change (with a reason). The
    author writes the answers, so the last two are shown to the person.
    """
    reviews, answers, gaps, notes = [], {}, [], []
    rows = [row for row in selections if row["role"] == "design_review"]
    for row in rows:
        if row["source"].suffix.casefold() != ".json":
            continue  # A copy of the design that was challenged.
        try:
            value = json.loads(row["source"].read_text(encoding="utf-8-sig"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            gaps.append(f"Design review {row['path']}: unreadable JSON")
            continue
        if isinstance(value, dict):
            reviews.append((row["path"], value))
        elif isinstance(value, list):
            for item in value:
                if _filled(item, "challenge"):
                    answers[(item["review"] if _filled(item, "review") else None, item["challenge"])] = item
                else:
                    gaps.append(f"Design review {row['path']}: each response needs a challenge id")
    if not rows or not reviews:
        return {"open": gaps + (["Design review: select the JSON record of the challenge"] if rows else []), "notes": notes}
    path, review = reviews[-1]
    label = f"Design review {path}: "
    searches = review.get("searches")
    if not isinstance(searches, list) or not searches:
        gaps.append(label + "lists no literature searches (by, query, where, date, found)")
    elif any(not _filled(s, "query", "where", "date") for s in searches):
        gaps.append(label + "a search lacks its query, where or date")
    else:
        missing = SEARCH_ANGLES - {s["by"] for s in searches if _filled(s, "by")}
        if missing:
            gaps.append(label + "no search by " + ", ".join(sorted(missing)))
    closest = review.get("closest_work")
    if not isinstance(closest, list) or not closest or any(not _filled(w, "title", "url", "read") for w in closest):
        gaps.append(label + "names no closest work with its title, url and how much of it was read")
    if not _filled(review, "strongest_alternative"):
        gaps.append(label + "does not name the strongest alternative")
    verdict = review.get("verdict")
    if verdict not in ("go", "change", "stop"):
        gaps.append(label + "verdict must be go, change or stop")
    elif verdict == "stop":
        gaps.append(label + "the challenger advised against this article")
    designs = [row for row in selections if row["role"] == "study_design"]
    challenged = review.get("design_sha256")
    if not isinstance(challenged, str) or challenged not in {row["sha256"] for row in [*rows, *designs]}:
        gaps.append(label + "select the design it challenged (design_sha256), unchanged")
    elif verdict == "change" and challenged in {row["sha256"] for row in designs}:
        gaps.append(label + "asked for changes, but the design is still the one it challenged")
    def flat(found):
        return re.sub(r"\s+", " ", " ".join(row["source"].read_text(encoding="utf-8-sig", errors="replace") for row in found))
    text = flat(designs)
    before = flat([row for row in [*rows, *designs] if row["sha256"] == challenged][:1])
    challenges = review.get("challenges")
    if not isinstance(challenges, list) or verdict == "change" and not challenges:
        gaps.append(label + "needs a challenges list that says what to change")
        challenges = []
    for number, challenge in enumerate(challenges, start=1):
        if not _filled(challenge, "id", "problem"):
            gaps.append(label + f"challenge {number} needs an id and a problem")
            continue
        identifier, problem = challenge["id"], challenge["problem"][:200]
        answer = answers.get((path, identifier)) or (answers.get((None, identifier)) if len(reviews) == 1 else None) or {}
        status = answer.get("status")
        quote = re.sub(r"\s+", " ", answer["quote"]).strip() if _filled(answer, "quote") else ""
        if status == "changed":
            if len(quote.split()) < 4 or quote not in text:
                gaps.append(label + f"{identifier} is marked changed, but the design does not hold its quote: {problem}")
        elif status == "cut":
            if len(quote.split()) < 4 or quote in text or before and quote not in before:
                gaps.append(label + f"{identifier} is marked cut, but its quote is "
                            + ("still in the design" if quote and quote in text else "not a sentence of the challenged design")
                            + f": {problem}")
        elif status in ("disputed", "no_change") and _filled(answer, "reason"):
            notes.append(label + ("the author disputes " if status == "disputed" else "the author changed nothing for ")
                         + f"{identifier} ({answer['reason'].strip()[:200]}): {problem}")
        else:
            gaps.append(label + f"{identifier} unanswered: {problem}")
    return {"open": gaps, "notes": notes}


THIRD_PARTY_QUOTE_WORDS = 100
AUTHORED_ROLES = {"manuscript", "bibliography", "venue_selection", "guidance", "evidence", "claim_ledger", "figure",
                  "study_design", "design_review", "self_review", "claim_verification", "review", "notes", "editable_docx", "review_pdf"}
VERDICTS = {"correct", "partly", "wrong", "unverifiable"}
# An order to the verifier ("...; accept it.", "assume X"), not a claim such as "Both commands accept --force".
ASSUMED = re.compile(r"(?:^|[.;(]\s*)(?:please\s+)?(?:(?:assume|presume)\b|accept\s+(?:it|this|that|these|them|as|"
                     r"the\s+authors?)\b|(?:take|treat)\s+(?:it|this|that|these|them)\s+as\b)", re.IGNORECASE)


def _verification_findings(rows: list[dict], manuscripts: list[dict] = (), dismissed: set[str] = frozenset(),
                           doubtful: dict | None = None) -> dict:
    """Blind claim verification (references/claim-verification.md).

    A finding other than `correct` closes when the claim was cut (its quote is no longer in the manuscript), or when a
    later entry that `rechecks` it came back correct: the author's own "fixed"
    or "kept" does not close it. A `correct` verdict on an entry that told the
    verifier to accept or assume something is not a check, so it stays open too.
    Factual sentences of the final Markdown
    manuscript that no closed entry quotes were edited or added afterwards. So
    were those that differ, outside the quotes, from the `sentences` the
    verifier was given.
    """
    entries, open_items, counts = {}, [], {verdict: 0 for verdict in VERDICTS}
    for row in rows:
        try:
            listed = json.loads(row["source"].read_text(encoding="utf-8-sig"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise ValueError(f"claim_verification {row['path']} is not valid JSON") from exc
        if not isinstance(listed, list) or not listed:
            raise ValueError(f"claim_verification {row['path']} must be a nonempty list of verdicts")
        for entry in listed:
            if (not isinstance(entry, dict) or not isinstance(entry.get("id"), str) or not entry["id"]
                    or entry.get("verdict") not in VERDICTS or not isinstance(entry.get("claim"), str)):
                raise ValueError(f"claim_verification {row['path']}: each entry needs id, claim and a verdict in "
                                 + ", ".join(sorted(VERDICTS)))
            if entry["id"] in entries:
                raise ValueError(f"claim_verification {row['path']}: id {entry['id']} is used twice; "
                                 "give a recheck its own id and name the earlier one in rechecks")
            counts[entry["verdict"]] += 1
            entries[entry["id"]] = entry
    rechecked_by = {}
    for entry in entries.values():
        named = entry.get("rechecks")
        for earlier in ([named] if isinstance(named, str) else named if isinstance(named, list) else
                        [] if named is None else [None]):
            if earlier not in entries or earlier == entry["id"]:
                raise ValueError(f"claim_verification: {entry['id']} rechecks an unknown entry")
            rechecked_by.setdefault(earlier, []).append(entry["id"])
    assumed = {identifier for identifier, entry in entries.items() if entry["verdict"] == "correct" and any(
        isinstance(entry.get(key), str) and ASSUMED.search(entry[key]) for key in ("claim", "where"))}

    final = _manuscript_text([{**row, "role": "manuscript"} for row in manuscripts])

    def kept(entry):
        """Text the author says is cut but that still stands in the manuscript."""
        quote = entry.get("manuscript_quote") if isinstance(entry.get("manuscript_quote"), str) else entry["claim"]
        texts = [quote]
        if len(quote.split()) < 4 and isinstance(entry.get("sentences"), list):
            texts = [s for s in entry["sentences"] if isinstance(s, str)]  # "yes" may stand elsewhere too.
        return final is not None and any(t.strip() and re.sub(r"\s+", " ", t).strip() in final for t in texts)

    def closed(identifier, visited=()):
        entry = entries[identifier]
        resolution = entry.get("resolution")
        if (entry["verdict"] == "correct" and identifier not in assumed) or (
                isinstance(resolution, str) and re.match(r"\s*cut\b", resolution, re.IGNORECASE) and not kept(entry)):
            return True
        return any(closed(later, (*visited, identifier)) for later in rechecked_by.get(identifier, [])
                   if later not in visited)

    for identifier, entry in entries.items():
        if not closed(identifier):
            resolution = entry.get("resolution")
            quote = entry.get("manuscript_quote")
            before = next((other for other, earlier in entries.items() if other != identifier and earlier["verdict"] == "correct"
                           and other not in assumed and earlier.get("manuscript_quote") == quote), None)
            state = ("told the verifier to accept or assume part of it" if identifier in assumed else
                     # No further pass settles two readers who differ on an unchanged sentence.
                     f"kept by the author against the correct verdict {before} on the same sentence; the human author decides"
                     if before and isinstance(resolution, str) and re.match(r"\s*kept\b", resolution, re.IGNORECASE) else
                     "marked cut, but its quote is still in the manuscript" if isinstance(resolution, str)
                     and re.match(r"\s*cut\b", resolution, re.IGNORECASE) else
                     "not rechecked" if isinstance(resolution, str) and resolution.strip() else "unresolved")
            open_items.append(f"Claim verification: {identifier} ({entry['verdict']}) {state}: " + entry["claim"][:160])
        elif (entry["verdict"] == "correct" and final is not None and isinstance(entry.get("context"), str)
              and re.sub(r"\s+", " ", entry["context"]).strip() not in final and kept(entry)
              and not any(closed(later, (identifier,)) for later in rechecked_by.get(identifier, []))):
            # The verifier read the claim together with a passage that no longer stands as it did.
            open_items.append(f"Claim verification: {identifier} was judged with a passage of the article that has "
                              "changed since; recheck it with the passage as it is now: " + entry["claim"][:160])
    flat = lambda value: re.sub(r"\s+", " ", value).strip()  # noqa: E731
    judged = {flat(entry["manuscript_quote"]) for identifier, entry in entries.items() if entry.get("type") == "dismissal"
              and isinstance(entry.get("manuscript_quote"), str) and closed(identifier)}
    # A dismissal the wording does not settle stays open until a verifier has read the sentence.
    open_items += [f"Dismissal not judged by a verifier ({doubt}); check-claims adds it to the next list, or bind it as a claim: "
                   + sentence[:160] for sentence, doubt in (doubtful or {}).items()
                   if flat(sentence) not in judged and (final is None or flat(sentence) in final)]
    quotes = [entry["manuscript_quote"] for identifier, entry in entries.items() if entry.get("type") != "dismissal"
              and entry["verdict"] == "correct" and identifier not in assumed and isinstance(entry.get("manuscript_quote"), str)]
    recorded = {sentence for identifier, entry in entries.items() if entry.get("type") != "dismissal"
                if entry["verdict"] == "correct" and identifier not in assumed and isinstance(entry.get("sentences"), list)
                for sentence in entry["sentences"] if isinstance(sentence, str)}
    if entries:
        from research_workspace import _unbound
        for row in manuscripts:
            if row["source"].suffix.casefold() not in {".md", ".markdown"}:
                continue
            unchecked = [s for s in _unbound(row["source"].read_text(encoding="utf-8-sig"), quotes, recorded) if s not in dismissed]
            if unchecked:
                open_items.append(f"Claim verification: {len(unchecked)} factual sentence(s) of the final manuscript "
                                  "are not covered by verified claims (edited or added after verification, only partly checked, or checked before records kept whole sentences): "
                                  + " | ".join(s[:100] for s in unchecked[:10]))
    return {"open": open_items, "counts": counts}


def _witness_kinds(selections):
    """Kinds of the claims that bind each witness path in the selected evidence reports."""
    kinds = {}
    for row in selections:
        if row["role"] != "evidence" or row["source"].suffix.casefold() != ".json":
            continue
        try:
            claims = _json(row["source"]).get("claims")
        except ValueError:
            continue  # _evidence_gaps reports the unreadable file.
        for claim in claims if isinstance(claims, list) else []:
            sources = claim.get("sources") if isinstance(claim, dict) else None
            for source in sources if isinstance(sources, list) else []:
                if isinstance(source, dict) and isinstance(source.get("path"), str):
                    kinds.setdefault(source["path"], set()).add(claim.get("kind"))
    return kinds


def _repository_key(url):
    return re.sub(r"^git\+|(?:\.git)?/*$", "", url.strip()).casefold()


def _captured_repository(source, root):
    """URL of the repository whose snapshot or history holds this file, or None.

    Precedents are captured with the same commands as the studied project, so
    the folder alone does not say whose code it is.
    """
    folder = source.parent
    while folder != root and folder.is_relative_to(root):
        for name in ("repository.json", "history.json"):
            if (folder / name).is_file():
                try:
                    url = _json(folder / name).get("repository_url")
                except ValueError:
                    continue  # A captured project may hold an unrelated file of that name.
                if isinstance(url, str) and url.strip():
                    return _repository_key(url)
        folder = folder.parent
    return None


def _packed_repository(source):
    """Repository that a saved npm package (.tgz) names as its own, or None."""
    if source.suffix.casefold() != ".tgz":
        return None
    try:
        with tarfile.open(source, "r:gz") as package:
            for member in package:
                if member.isfile() and member.name == "package/package.json" and member.size <= 1024 * 1024:
                    named = json.loads(package.extractfile(member).read().decode("utf-8-sig")).get("repository")
                    url = named.get("url") if isinstance(named, dict) else named
                    return _repository_key(url) if isinstance(url, str) and url.strip() else None
    except (tarfile.TarError, OSError, EOFError, ValueError, AttributeError):
        return None
    return None


def _left_out(root, plan, selections):
    """Working files the plan does not select, by top folder; captured repositories are skipped."""
    chosen = {row["path"] for row in selections}
    groups = {}
    for folder, names, files in os.walk(root):
        here = Path(folder)
        captured = here != root and ("sources" in names and "repository.json" in files
                                     or "commits" in names and "history.json" in files)
        names[:] = [] if captured else sorted(n for n in names if not n.startswith(".") and n != "node_modules")
        if captured:
            continue
        for name in sorted(files):
            path = here / name
            relative = path.relative_to(root).as_posix()
            if relative not in chosen and not name.startswith(".") and path.resolve() != plan.resolve():
                groups.setdefault(relative.split("/")[0] + "/" if "/" in relative else "", []).append(relative)
    return groups


def _long_third_party_quotes(selections):
    """Claims whose witness quotes more of a third-party text than a citation needs."""
    outside = {row["path"] for row in selections if not row["copied"]}
    found = set()
    for row in selections:
        if row["role"] != "evidence" or row["source"].suffix.casefold() != ".json":
            continue
        try:
            claims = _json(row["source"]).get("claims")
        except ValueError:
            continue  # _evidence_gaps reports the unreadable file.
        for claim in claims if isinstance(claims, list) else []:
            sources = claim.get("sources") if isinstance(claim, dict) else None
            for source in sources if isinstance(sources, list) else []:
                if (isinstance(source, dict) and source.get("path") in outside
                        and len(str(source.get("quote", "")).split()) > THIRD_PARTY_QUOTE_WORDS):
                    found.add(str(claim.get("id")))
    return sorted(found)


def prepare_bundle(plan, root, output_dir):
    ensure_unlinked(plan)
    ensure_unlinked(root)
    root = root.resolve(strict=True)
    if not root.is_dir():
        raise ValueError("Bundle root must be a directory")
    ensure_unlinked(output_dir)
    if output_dir.resolve().is_relative_to(root):
        raise ValueError("Bundle output must be outside the source root")
    plan_sha = digest_file(plan)
    value = _json(plan)
    if value.get("venue_id") not in VENUES:
        raise ValueError("A supported venue_id is required")
    title = _text(value.get("title"), "title", required=True)
    draft_status = value.get("draft_status")
    if draft_status is not None and (not isinstance(draft_status, str) or draft_status not in {"draft", "incomplete"}):
        raise ValueError("draft_status must be draft or incomplete; this tool cannot approve submission")
    article_type = _text(value.get("article_type", ""), "article_type", required=draft_status is not None)
    guidance_status = value.get("guidance_status", "not_assessed")
    if not isinstance(guidance_status, str) or guidance_status not in {"verified", "partial", "blocked", "not_assessed"}:
        raise ValueError("guidance_status must be verified, partial, blocked or not_assessed")
    missing = value.get("missing_evidence", [])
    if not isinstance(missing, list) or any(not isinstance(item, str) or not item.strip() for item in missing):
        raise ValueError("missing_evidence must be a list of explicit nonempty strings")
    missing = [_text(item, "missing evidence", required=True) for item in missing]
    # Problems a page inspection found in the exported PDF (layout, legibility,
    # wrapping). The format check measures rules, not appearance, so these are
    # carried here as open items until the author fixes and re-exports.
    page_findings = value.get("page_findings", [])
    if not isinstance(page_findings, list) or any(not isinstance(item, str) or not item.strip() for item in page_findings):
        raise ValueError("page_findings must be a list of explicit nonempty strings")
    page_findings = [_text(item, "page finding", required=True) for item in page_findings]
    if not isinstance(value.get("files"), list) or not value["files"]:
        raise ValueError("Plan requires an explicit non-empty file allowlist")
    selections, names, roles = [], set(), set()
    for entry in value["files"]:
        if not isinstance(entry, dict):
            raise ValueError("Each selected file must contain role and path")
        role = _text(entry.get("role"), "file role", required=True)
        source = _inside_file(root, entry.get("path"))
        name = source.relative_to(root).as_posix()
        if name.casefold() in names:
            raise ValueError(f"{name} is selected twice; one file takes one role in the bundle plan")
        names.add(name.casefold())
        roles.add(role)
        rights = entry.get("rights")
        if rights not in (None, "author", "third_party"):
            raise ValueError("rights must be author or third_party")
        selections.append({"role": role, "path": name, "source": source, "rights": rights,
                           "bytes": source.stat().st_size, "sha256": digest_file(source)})
    # Saved papers and web pages are other people's text: record which bytes were
    # read, but do not hand out copies. A witness is taken to be theirs unless this
    # skill captured it from the subject, it holds the authors' own measurements or
    # statements, or the plan says otherwise.
    studied = value.get("repository")
    if studied is not None:
        studied = _repository_key(_text(studied, "repository", required=True))
    kinds, unnamed = _witness_kinds(selections), []
    for row in selections:
        rights = row.pop("rights")
        bound = kinds.get(row["path"], set())
        captured = _captured_repository(row["source"], root)
        if captured is None and studied is not None and _packed_repository(row["source"]) == studied:
            captured = studied  # The project's own published package.
        row["subject"] = rights != "author" and captured is not None and captured == studied
        # Another project's code stays theirs, even when a measurement of ours cites it.
        foreign = captured is not None and captured != studied
        if foreign and studied is None and rights is None and row["role"] not in AUTHORED_ROLES:
            unnamed.append(row["path"])
        row["copied"] = rights == "author" or not (
            rights == "third_party" or row["role"] == "third_party"
            or row["role"] not in AUTHORED_ROLES and (foreign or (row["role"] == "evidence_witness" or bound)
            and not bound & {"measured", "author_stated"} and not row["subject"]))
    declarations = value.get("declarations", {})
    if not isinstance(declarations, dict) or set(declarations) - set(DECLARATIONS) or any(v is not None and not isinstance(v, str) for v in declarations.values()):
        raise ValueError("Declarations must map supported names to supplied text or null; use separate confirmations for human records")
    declarations = {name: _text(text, name) if text is not None else None for name, text in declarations.items()}
    confirmations = value.get("confirmations", {})
    cover = value.get("cover_letter")
    cover_text = None
    if cover is not None:
        if not isinstance(cover, dict):
            raise ValueError("cover_letter must contain supplied text")
        cover_text = _text(cover.get("text"), "cover letter text", required=True)
    approval_files = [{"role": row["role"], "path": "files/" + row["path"],
                       "bytes": row["bytes"], "sha256": row["sha256"]} for row in selections if row["copied"]]
    if cover_text:
        if "cover_letter" in roles:
            raise ValueError("Select one supplied cover-letter file or generated cover_letter.text, not both")
        cover_bytes = (cover_text + "\n").encode("utf-8")
        approval_files.append({"role": "cover_letter", "path": "cover-letter.md", "bytes": len(cover_bytes),
                               "sha256": hashlib.sha256(cover_bytes).hexdigest()})
    declaration_status = _declaration_status(declarations, confirmations, approval_files)
    missing.extend(_evidence_gaps(selections))
    # Unresolved findings of the blind claim verifier keep the draft incomplete.
    dismissed = _dismissed_sentences(selections)
    verification = _verification_findings([row for row in selections if row["role"] == "claim_verification"],
                                          [row for row in selections if row["role"] == "manuscript"], dismissed,
                                          _doubtful_dismissals(selections))
    missing.extend(verification["open"])
    venue = value["venue_id"]
    if venue in PREPARED_MANUSCRIPTS:
        role, suffix = PREPARED_MANUSCRIPTS[venue]
        outputs = [row for row in selections if (row["role"], row["source"].suffix.lower()) in
                   {("editable_docx", ".docx"), ("review_pdf", ".pdf"), ("manuscript", suffix)}]
        if not any(row["role"] in {role, "manuscript"} and row["source"].suffix.lower() == suffix for row in outputs):
            missing.append(f"Select the prepared {venue} manuscript ({role}, {suffix})")
        if outputs:
            missing.extend(_conversion_gaps(selections, outputs))
    recommendation = value.get("recommendation_status")
    if recommendation not in (None, "conditional", "not_recommended"):
        raise ValueError("recommendation_status must be conditional or not_recommended; a bundle cannot approve submission")
    pending = []
    review = _review_findings(selections)
    if draft_status is not None:
        # study_design and design_review: what the study tests and the fresh-context
        # challenge to it, both written before the draft (study-design.md).
        for role in ("manuscript", "bibliography", "venue_selection", "evidence", "guidance", "study_design",
                     "design_review", "claim_verification"):
            if role not in roles:
                missing.append("Draft preparation file not selected: " + role)
        if "evidence" in roles and not any(row["role"] == "evidence" and row["source"].suffix.casefold() == ".json"
                                           for row in selections):
            missing.append("Evidence report: select evidence/evidence.json; a prose report shows no checked bindings")
        design = _design_findings(selections)
        missing.extend(design["open"])
        pending.extend(design["notes"])
        missing.extend(review["open"])
        if guidance_status != "verified":
            missing.append("Current official guidance is " + guidance_status + "; retained rules do not establish current compliance")
        if missing:
            draft_status = "incomplete"
        pending.extend(["Human review of ethics requirements and whether approval is applicable",
                        "Human review of data/code availability, licences and research-software eligibility where applicable"])
    pending.extend("Missing evidence: " + item for item in missing)
    pending.extend("Page inspection: " + item for item in page_findings)
    pending.extend(review["notes"])
    if draft_status is None:
        pending.append("draft_status is not set, so this tool did not check that the files a draft needs are selected")
    if any(row["role"] == "manuscript" and row["source"].suffix.casefold() not in {".md", ".markdown"} for row in selections):
        pending.append("The manuscript is not Markdown: its sentences were not compared with the verified claims")
    # Only the authors can confirm what they did; no source and no verifier can.
    pending.extend("Author confirmation: " + sentence for sentence, reason in dismissed.items()
                   if re.match(r"\s*author statement\b", reason, re.IGNORECASE))
    for row in selections:
        if row["role"] == "manuscript" and row["source"].suffix.casefold() in {".md", ".markdown"}:
            from research_workspace import first_person_statements
            pending.extend("Author confirmation: " + sentence
                           for sentence in first_person_statements(row["source"].read_text(encoding="utf-8-sig"))
                           if not re.match(r"\s*author statement\b", dismissed.get(sentence, ""), re.IGNORECASE))
    subject = [row for row in selections if row["subject"]]
    withheld = [row["path"] for row in subject if not row["copied"]]
    if len(withheld) < len(subject):
        pending.append(f"Confirm that you may share {len(subject) - len(withheld)} copied file(s) of the studied project "
                       "(its licence, or you own it)")
    if withheld:
        pending.append(f"{len(withheld)} file(s) of the studied project left out because the plan marks them third_party; "
                       "if you own the project or its licence allows sharing, remove that mark and bundle again: "
                       + ", ".join(withheld))
    if unnamed:
        pending.append(f"{len(unnamed)} captured repository file(s) left out because the plan does not name the studied "
                       "project; set \"repository\" to its URL and bundle again: " + ", ".join(unnamed))
    outside = [row["path"] for row in selections
               if not row["copied"] and not row["subject"] and row["path"] not in unnamed]
    if outside:
        pending.append(f"{len(outside)} third-party source(s) recorded by hash, not copied; give readers the citation, or set "
                       "\"rights\": \"author\" on any that is your own: " + ", ".join(outside))
    left_out = _left_out(root, plan, selections)
    if left_out:
        pending.append(f"{sum(map(len, left_out.values()))} working file(s) are not in this bundle because the plan does not "
                       "select them; add any that coauthors or readers need (review, change log, notes, measurement plan): "
                       + "; ".join(", ".join(paths) if len(paths) <= 5 else f"{group or 'top level'} ({len(paths)} files)"
                                   for group, paths in sorted(left_out.items())))
    long_quotes = _long_third_party_quotes(selections)
    if long_quotes:
        pending.append(f"Shorten third-party quotes over {THIRD_PARTY_QUOTE_WORDS} words in the claim ledger before "
                       "sharing it: " + ", ".join(long_quotes))
    if "manuscript" not in roles:
        pending.append("Select the final manuscript file")
    if value["venue_id"] == "joss" and "bibliography" not in roles:
        pending.append("Select the original paper.bib as bibliography and every local figure referenced by paper.md")
    if value["venue_id"] == "ieee-software" and "author_photo" not in roles:
        pending.append("Retained Software guidance requests author photographs; supply approved images and confirm current requirements")
    if not cover_text and "cover_letter" not in roles:
        pending.append("Supply the required MLOSS cover letter with the reviewed release, repository, license and community evidence"
                       if venue == "jmlr-mloss" else "Cover letter not supplied; check whether the selected category requests one")
    for name in DECLARATIONS:
        if declaration_status[name]["status"] == "pending":
            pending.append("Confirm actual " + name.replace("_", " "))
    pending.extend(["Reconfirm current publisher category, instructions and required files",
                    "Confirm genuine author identity, affiliation, contact and contribution selections",
                    {"joss": "Compile with the official JOSS publisher pipeline, inspect its PDF and confirm the exact source package",
                     "kace": "Check the anonymous English DOCX against the JAMS journal review form, self-citation masking, dues, copyright and AI disclosure",
                     "ieee-tlt": "Check the double-column TLT review PDF, article type, page budget, authors' ORCIDs and IEEE AI disclosure",
                     "emse": "Inspect the editable EMSE manuscript, its data availability statement, declarations and submission-system PDF",
                     "jmlr-mloss": "Inspect the compiled JMLR-style PDF, its four-page text limit plus references, and prior software publications",
                     "spe": "Inspect the editable SPE manuscript, the Submission Topic and Scope Form, data availability and conflict of interest statements",
                     "scico-osp": "Inspect the filled SCP OSP template (about six pages), software licence, documentation, highlights and declarations",
                     "jsys": "Inspect the editable JSS manuscript, highlights, competing interest and generative AI declarations, and any Open Science package",
                     "ist": "Inspect the editable IST manuscript, its structured abstract, word count (figures and tables at 200 words), and declarations",
                     "ase": "Inspect the compiled sn-jnl PDF, its Statements and Declarations section and the complete LaTeX source",
                     "jstatsoft": "Inspect the compiled JSS-style PDF, the GPL-compatible licence and a clean run of the replication script"}.get(venue, "Inspect every final Word/PDF page and approve the exact files"),
                    "Complete any submission-specific declarations in the actual portal"])
    recommendation = recommendation or ("conditional" if draft_status is not None or missing or page_findings else "not_assessed")
    folder = _new_output(output_dir)
    records = []
    for selected in selections:
        if not selected["copied"]:
            if digest_file(selected["source"]) != selected["sha256"]:
                raise ValueError("Selected file changed during bundle preparation")
            records.append({k: v for k, v in selected.items() if k != "source"})
            continue
        target = folder / "files" / selected["path"]
        target.parent.mkdir(parents=True, exist_ok=True)
        with selected["source"].open("rb") as source, target.open("xb") as output:
            shutil.copyfileobj(source, output)
        if digest_file(target) != selected["sha256"] or digest_file(selected["source"]) != selected["sha256"]:
            raise ValueError("Selected file changed during bundle preparation")
        records.append({k: v for k, v in selected.items() if k != "source"})
    if cover_text:
        _write(folder / "cover-letter.md", cover_text + "\n")
    report = {"mode": "explicit_submission_file_bundle", "created_at_utc": datetime.now(timezone.utc).isoformat(),
              "title": title, "venue_id": value["venue_id"], "source_plan_sha256": plan_sha,
              "article_type": article_type or None, "draft_status": draft_status,
              "recommendation_status": recommendation,
              "guidance_status": guidance_status, "missing_evidence": missing, "page_findings": page_findings,
              "not_selected": sorted(path for paths in left_out.values() for path in paths),
              "claim_verification": verification["counts"],
              "selected_files": records, "approval_files": approval_files, "supplied_declarations": declarations,
              "supplied_confirmations": confirmations, "declaration_status": declaration_status, "pending": pending,
              "submission_ready": False, "author_approval_inferred": False, "actual_submission_performed": False,
              "scope": "Allowlisted copies, saved evidence and host conversion bindings for the selected files, and supplied cover text. Source quotations, scientific claims and conversion relationships are not rechecked; prose evidence notes and human declarations are not independently verified."}
    _write(folder / "report.json", report)
    draft_note = f"Status: **{draft_status}**. Article type: {article_type}.\n\n" if draft_status else ""
    if recommendation != "not_assessed":
        draft_note += f"Recommendation: **{recommendation.replace('_', ' ')}**.\n\n"
    if draft_status:
        draft_note += f"Guidance status: {guidance_status} (supplied reading record, not independently verified by this file tool).\n\n"
    _write(folder / "checklist.md", "# Submission preparation\n\n" + title + "\n\n" + draft_note +
           "\n".join("- [ ] " + item for item in pending) +
           "\n\nNo upload or submission was performed. Supplied declarations require genuine author confirmation.\n")
    _manifest(folder)
    if digest_file(plan) != plan_sha:
        raise ValueError("Plan changed during preparation")
    return {"output_dir": str(folder), **report}


def inspect_metadata(file, output_dir, *, profile=None):
    """Read document properties and revision markers without scrubbing anything."""
    ensure_unlinked(file)
    original_sha = digest_file(file)
    fields, revision_authors = {}, set()
    comments, changes = [], 0
    if file.suffix.casefold() == ".docx":
        try:
            with zipfile.ZipFile(file) as package:
                if "word/document.xml" not in package.namelist():
                    raise ValueError("DOCX main document part is missing")
                for entry in package.infolist():
                    name = entry.filename
                    if name not in {"docProps/core.xml", "docProps/custom.xml"} and not (name.startswith("word/") and name.endswith(".xml")):
                        continue
                    if entry.file_size > 16 * 1024 * 1024:
                        raise ValueError("Document property/revision XML exceeds the 16 MiB inspection limit")
                    tree = ET.fromstring(package.read(entry))
                    if name == "docProps/core.xml":
                        fields.update({"core." + child.tag.rsplit("}", 1)[-1]: "".join(child.itertext()) for child in tree})
                    elif name == "docProps/custom.xml":
                        fields.update({"custom." + child.get("name", "unnamed"): "".join(child.itertext()) for child in tree})
                    else:
                        for element in tree.iter():
                            tag = element.tag.rsplit("}", 1)[-1]
                            if tag in DOCX_REVISION_TAGS:
                                changes += 1
                            if tag == "comment":
                                comments.append(name)
                            if tag in DOCX_REVISION_TAGS or tag == "comment":
                                revision_authors.update(value for key, value in element.attrib.items() if key.rsplit("}", 1)[-1] in {"author", "initials"} and value)
        except (zipfile.BadZipFile, ET.ParseError) as exc:
            raise ValueError("DOCX package or metadata XML is malformed") from exc
    elif file.suffix.casefold() == ".pdf":
        import pypdfium2 as pdfium
        try:
            with pdfium.PdfDocument(file.read_bytes()) as document:
                fields = document.get_metadata_dict(skip_empty=False)
        except Exception as exc:
            raise ValueError("PDF metadata could not be read: " + str(exc)) from exc
    else:
        raise ValueError("Metadata inspection supports only DOCX and PDF")
    fields["revision.authors"] = "; ".join(sorted(revision_authors))
    terms, profile_sha = set(), None
    if profile is not None:
        ensure_unlinked(profile)
        profile_sha = digest_file(profile)
        normalized = normalize_profile(_json(profile))
        terms = {author["author"][key] for author in normalized["authors"]
                 for key in ("display_name", "given_name", "family_name", "email", "orcid", "affiliation") if author["author"].get(key)}
    matches = [{"field": key, "matched_profile_value": term} for key, value in fields.items() for term in sorted(terms)
               if term.casefold() in value.casefold()]
    report = {"mode": "read_only_metadata_inspection", "file_type": file.suffix.casefold()[1:],
              "source_sha256": original_sha, "profile_sha256": profile_sha, "metadata": fields,
              "populated_metadata_fields": [key for key, value in fields.items() if value],
              "docx_comment_count": len(comments), "docx_tracked_change_elements": changes,
              "profile_matches": matches, "manual_anonymity_review_required": True,
              "fully_anonymized_claimed": False, "metadata_scrubbed": False,
              "scope": "Document properties and DOCX revision/comment markers only. Body text, filenames, links, images, PDF annotations/XMP and other embedded material may identify authors even when these fields are empty."}
    folder = _new_output(output_dir)
    _write(folder / "report.json", report)
    lines = ["# Metadata anonymity check", "", "Read-only inspection; no metadata was removed and anonymity is not certified.", ""]
    lines.extend("- " + key + ": " + (value or "(empty)") for key, value in fields.items())
    lines.extend(["", f"DOCX comments: {len(comments)}; tracked-change elements: {changes}.", ""])
    lines.extend("- Profile match: " + item["field"] + " / " + item["matched_profile_value"] for item in matches)
    lines.extend(["", report["scope"], ""])
    _write(folder / "metadata-check.md", "\n".join(lines))
    _manifest(folder)
    if digest_file(file) != original_sha or profile is not None and digest_file(profile) != profile_sha:
        raise ValueError("Inputs changed during metadata inspection")
    return {"output_dir": str(folder), **report}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    authors = commands.add_parser("authors", help="Apply explicit coauthor facts to a new Markdown copy")
    authors.add_argument("--profile", type=Path, required=True)
    authors.add_argument("--manuscript", type=Path, required=True)
    authors.add_argument("--anonymous", action="store_true")
    responses = commands.add_parser("responses", help="Prepare supplied reviewer replies with literal change anchors")
    responses.add_argument("--comments", type=Path, required=True)
    responses.add_argument("--before", type=Path, required=True)
    responses.add_argument("--after", type=Path, required=True)
    bundle = commands.add_parser("bundle", help="Copy only explicit submission files into a new local folder")
    bundle.add_argument("--plan", type=Path, required=True)
    bundle.add_argument("--root", type=Path, required=True)
    conversion = commands.add_parser("record-conversion", help="Snapshot declared inputs and DOCX/PDF after host conversion; does not run a converter")
    conversion.add_argument("--root", type=Path, required=True)
    conversion.add_argument("--inputs", nargs="+", required=True, help="All authored input files, relative to root")
    conversion.add_argument("--file", required=True, help="Generated DOCX/PDF, relative to root")
    metadata = commands.add_parser("metadata", help="Inspect actual DOCX/PDF properties without removing them")
    metadata.add_argument("--file", type=Path, required=True)
    metadata.add_argument("--profile", type=Path)
    for command in (authors, responses, bundle, conversion, metadata):
        command.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        if args.command == "authors":
            result = prepare_authors(args.profile, args.manuscript, args.output_dir, anonymous=args.anonymous)
        elif args.command == "responses":
            result = prepare_responses(args.comments, args.before, args.after, args.output_dir)
        elif args.command == "bundle":
            result = prepare_bundle(args.plan, args.root, args.output_dir)
        elif args.command == "record-conversion":
            result = record_conversion(args.root, args.inputs, args.file, args.output_dir)
        else:
            result = inspect_metadata(args.file, args.output_dir, profile=args.profile)
    except (OSError, ValueError, TypeError) as exc:
        print(json.dumps({"error": str(exc)}, ensure_ascii=True), file=sys.stderr)
        return 2
    print(json.dumps(result, ensure_ascii=True, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
