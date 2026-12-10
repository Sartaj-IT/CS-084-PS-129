
import csv
import uuid
from datetime import datetime, timezone
from pathlib import Path

from config import DISPUTES_CSV
from modules.matches import get_match


VALID_STATUSES = {"open", "under_review", "resolved", "rejected"}


def _now():
    return datetime.now(timezone.utc).isoformat()


def _read():
    path = Path(DISPUTES_CSV)
    if not path.exists():
        return []
    with path.open("r", newline="", encoding="utf-8") as file:
        return list(csv.DictReader(file))


def _write(rows):
    path = Path(DISPUTES_CSV)
    path.parent.mkdir(parents=True, exist_ok=True)

    fields = [
        "dispute_id", "match_id", "team_id", "description",
        "evidence_ref", "submitted_at", "status", "resolution",
        "resolved_by", "resolved_at", "history"
    ]

    temp = path.with_suffix(path.suffix + ".tmp")
    with temp.open("w", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)

    temp.replace(path)


def create_dispute(match_id, team_id, description, evidence_ref=""):
    match = get_match(match_id)

    team_id = str(team_id).strip()
    if team_id not in {match["team_a"], match["team_b"]}:
        raise ValueError("Only teams participating in this match can submit a dispute")

    description = str(description).strip()
    if not description:
        raise ValueError("Dispute description is required")

    rows = _read()
    dispute_id = "DSP-" + uuid.uuid4().hex[:8].upper()
    timestamp = _now()

    record = {
        "dispute_id": dispute_id,
        "match_id": match_id,
        "team_id": team_id,
        "description": description,
        "evidence_ref": str(evidence_ref).strip(),
        "submitted_at": timestamp,
        "status": "open",
        "resolution": "",
        "resolved_by": "",
        "resolved_at": "",
        "history": f"open:{timestamp}",
    }

    rows.append(record)
    _write(rows)
    return record


def get_dispute(dispute_id):
    for row in _read():
        if row["dispute_id"] == dispute_id:
            return row
    raise KeyError(f"Dispute not found: {dispute_id}")


def list_disputes(status=None, match_id=None, team_id=None):
    rows = _read()

    if status is not None:
        status = str(status).strip().lower()
        if status not in VALID_STATUSES:
            raise ValueError("Invalid dispute status")
        rows = [r for r in rows if r["status"] == status]

    if match_id is not None:
        rows = [r for r in rows if r["match_id"] == match_id]

    if team_id is not None:
        rows = [r for r in rows if r["team_id"] == team_id]

    return rows


def _change_status(dispute_id, new_status, resolution="", resolved_by=""):
    if new_status not in VALID_STATUSES:
        raise ValueError("Invalid dispute status")

    rows = _read()
    target = next(
        (r for r in rows if r["dispute_id"] == dispute_id), None
    )

    if target is None:
        raise KeyError(f"Dispute not found: {dispute_id}")

    old_status = target["status"]

    allowed = {
        "open": {"under_review", "rejected"},
        "under_review": {"resolved", "rejected"},
        "resolved": {"open"},
        "rejected": {"open"},
    }

    if new_status not in allowed.get(old_status, set()):
        raise ValueError(
            f"Cannot change dispute from {old_status} to {new_status}"
        )

    timestamp = _now()
    target["status"] = new_status
    target["history"] += f";{new_status}:{timestamp}"

    if new_status in {"resolved", "rejected"}:
        target["resolution"] = str(resolution).strip()
        target["resolved_by"] = str(resolved_by).strip()
        target["resolved_at"] = timestamp
    else:
        target["resolution"] = ""
        target["resolved_by"] = ""
        target["resolved_at"] = ""

    _write(rows)
    return target


def start_dispute_review(dispute_id):
    return _change_status(dispute_id, "under_review")


def resolve_dispute(dispute_id, resolution, resolved_by):
    if not str(resolution).strip() or not str(resolved_by).strip():
        raise ValueError("Resolution and reviewer are required")
    return _change_status(
        dispute_id, "resolved", resolution, resolved_by
    )


def reject_dispute(dispute_id, reason, resolved_by):
    if not str(reason).strip() or not str(resolved_by).strip():
        raise ValueError("Rejection reason and reviewer are required")
    return _change_status(
        dispute_id, "rejected", reason, resolved_by
    )


def reopen_dispute(dispute_id):
    return _change_status(dispute_id, "open")
