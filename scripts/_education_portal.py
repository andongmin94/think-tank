"""Author-operated portal handoff from a checked, allowlisted preparation bundle."""
from datetime import datetime, timezone
import json
import webbrowser

from _education import PORTALS, fields
from _prepared_checks import validate_prepared
from _publication_files import digest_file, ensure_unlinked
from _publication_venues import PREPARED_MANUSCRIPTS
from submission_support import _inside_file


def handoff(bundle, *, launch=False, receipt=None, source=None, venue=None):
    ensure_unlinked(bundle)
    bundle = bundle.resolve(strict=True)
    manifest = _inside_file(bundle, "manifest.json")
    inventory = json.loads(manifest.read_text(encoding="utf-8"))["files"]
    if not any(row["path"] == "report.json" for row in inventory):
        raise ValueError("Bundle manifest lacks report.json")
    for row in inventory:
        if digest_file(_inside_file(bundle, row["path"])) != row["sha256"]:
            raise ValueError("Bundle changed. Prepare a fresh bundle before opening the portal.")
    report = json.loads((bundle / "report.json").read_text(encoding="utf-8"))
    target = report["venue_id"]
    if target not in PORTALS or (venue and target != venue):
        raise ValueError("Select the matching kace or ieee-tlt bundle.")
    if (report["missing_evidence"] or report["page_findings"] or report["draft_status"] == "incomplete"
            or report["recommendation_status"] == "not_recommended"):
        raise ValueError("Resolve the open findings in checklist.md first.")
    selected = {}
    for row in report["selected_files"]:
        if row["copied"]:
            path = _inside_file(bundle, "files/" + row["path"])
            if digest_file(path) != row["sha256"]:
                raise ValueError("Bundle file differs from the selection.")
            selected.setdefault(row["role"], []).append(path)
    role, suffix = PREPARED_MANUSCRIPTS[target]
    papers = selected.get("manuscript", [])
    files = selected.get(role, [])
    if len(papers) != 1 or papers[0].suffix.lower() != ".md" or len(files) != 1 or files[0].suffix.lower() != suffix:
        raise ValueError(f"Select one Markdown manuscript and one {role} file.")
    if source:
        ensure_unlinked(source)
        if digest_file(source) != digest_file(papers[0]):
            raise ValueError("The active manuscript differs from the bundle.")
    text = papers[0].read_text(encoding="utf-8-sig")
    front = fields(text)
    review = files[0]
    checks = validate_prepared(text, target, pdf=review if target == "ieee-tlt" else None)
    if (checks["blockers"] or not front["keywords"] or front["title"] != report["title"]
            or any(x["id"] == "references" for x in checks["items"])):
        raise ValueError("Check the bundle title, keywords and manuscript. " + " ".join(checks["blockers"]))
    if target == "kace":
        from docx import Document
        from docx.opc.exceptions import PackageNotFoundError
        try:
            document = Document(review)
        except (PackageNotFoundError, KeyError) as exc:
            raise ValueError("Unreadable KACE Word review file") from exc
        if document.core_properties.author or document.core_properties.last_modified_by:
            raise ValueError("Remove Word author and last editor metadata before anonymous review.")
    result = dict(venue_id=target, portal=PORTALS[target], title=front["title"], abstract=front["abstract"],
                  keywords=", ".join(front["keywords"]), upload_file=str(review), sha256=digest_file(review),
                  pending=checks["pending"] + report["pending"], actual_submission_performed=False,
                  submission_ready=False, author_action="Check every file and declaration, sign in, upload and submit in the portal.")
    if receipt is not None:
        if not (1 <= len(receipt.strip()) <= 120 and receipt.isprintable()):
            raise ValueError("Provide the manuscript ID issued by the journal")
        path = bundle.with_name(bundle.name + "-receipt.json")
        ensure_unlinked(path)
        record = dict(manuscript_id=receipt.strip(), venue_id=target, portal=PORTALS[target],
                      recorded_at=datetime.now(timezone.utc).isoformat(), upload_sha256=result["sha256"],
                      manifest_sha256=digest_file(manifest), origin="author_reported", verified_by_portal=False)
        with path.open("x", encoding="utf-8") as stream:
            json.dump(record, stream, ensure_ascii=False, indent=2)
        result["receipt"] = str(path)
    elif launch and not webbrowser.open(PORTALS[target]):
        raise ValueError("Open the author portal manually at " + PORTALS[target])
    return result
