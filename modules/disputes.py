
import csv
import uuid
from datetime import datetime, timedelta, timezone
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
        "resolved_by", "resolved_at", "history", "map_number",
        "replay_status",
    ]

    temp = path.with_suffix(path.suffix + ".tmp")
    with temp.open("w", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)

    temp.replace(path)


def create_dispute(
    match_id,
    team_id,
    description,
    evidence_ref="",
    *,
    submitted_at=None,
    map_number=None,
):
    match = get_match(match_id)

    team_id = str(team_id).strip()
    if team_id not in {match["team_a"], match["team_b"]}:
        raise ValueError("Only teams participating in this match can submit a dispute")

    description = str(description).strip()
    if not description:
        raise ValueError("Dispute description is required")
    if match.get("status") not in {"completed", "forfeited", "walkover"}:
        raise ValueError("A dispute can only be filed after a match result")

    try:
        result_time = datetime.fromisoformat(
            str(match["updated_at"]).replace("Z", "+00:00")
        )
    except (KeyError, TypeError, ValueError) as exc:
        raise ValueError("Match result is missing a valid result timestamp") from exc
    filed_time = submitted_at or datetime.now(timezone.utc)
    if not isinstance(filed_time, datetime):
        raise ValueError("submitted_at must be a datetime value")
    if result_time.tzinfo is None:
        result_time = result_time.replace(tzinfo=timezone.utc)
    if filed_time.tzinfo is None:
        filed_time = filed_time.replace(tzinfo=timezone.utc)
    result_time = result_time.astimezone(timezone.utc)
    filed_time = filed_time.astimezone(timezone.utc)
    if filed_time < result_time:
        raise ValueError("A dispute cannot be filed before the match result")
    if filed_time - result_time > timedelta(minutes=30):
        raise ValueError("A dispute must be filed within 30 minutes of the result")
    if map_number is not None:
        if isinstance(map_number, bool) or not isinstance(map_number, int) or map_number < 1:
            raise ValueError("map_number must be a positive integer")
        from modules.map_results import list_map_results

        if not any(
            row["map_number"] == map_number
            for row in list_map_results(match_id, current_only=True)
        ):
            raise ValueError(
                "A map dispute requires a persisted result for that map"
            )

    rows = _read()
    dispute_id = "DSP-" + uuid.uuid4().hex[:8].upper()
    timestamp = filed_time.isoformat()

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
        "map_number": "" if map_number is None else str(map_number),
        "replay_status": "",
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
        "resolved": set(),
        "rejected": set(),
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
    target = get_dispute(dispute_id)
    if target.get("map_number"):
        raise ValueError(
            "Map disputes require an explicit uphold or reject decision"
        )
    return _change_status(
        dispute_id, "resolved", resolution, resolved_by
    )


def reject_dispute(dispute_id, reason, resolved_by):
    if not str(reason).strip() or not str(resolved_by).strip():
        raise ValueError("Rejection reason and reviewer are required")
    return _change_status(
        dispute_id, "rejected", reason, resolved_by
    )


def uphold_dispute(dispute_id, resolved_by):
    """Approve a recorded group-map replay without fabricating its result."""
    if not str(resolved_by).strip():
        raise ValueError("Reviewer is required")
    rows = _read()
    target = next(
        (row for row in rows if row["dispute_id"] == dispute_id), None
    )
    if target is None:
        raise KeyError(f"Dispute not found: {dispute_id}")
    if target["status"] != "under_review":
        raise ValueError("Only a dispute under review can be upheld")
    if not target.get("map_number"):
        raise ValueError("An upheld map dispute must identify its map number")

    from modules.map_results import MAP_RESULTS_CSV, prepare_group_map_replay

    map_path = Path(MAP_RESULTS_CSV)
    snapshot = map_path.read_bytes() if map_path.exists() else None
    try:
        prepare_group_map_replay(
            target["match_id"], int(target["map_number"])
        )
        timestamp = _now()
        target.update({
            "status": "resolved",
            "resolution": "Upheld; map replay required",
            "resolved_by": str(resolved_by).strip(),
            "resolved_at": timestamp,
            "replay_status": "pending",
        })
        target["history"] += f";upheld:{timestamp};replay_pending:{timestamp}"
        _write(rows)
    except Exception:
        if snapshot is None:
            map_path.unlink(missing_ok=True)
        else:
            map_path.write_bytes(snapshot)
        raise
    return target


def get_pending_map_replay(match_id):
    return next(
        (
            row for row in _read()
            if row["match_id"] == str(match_id)
            and row.get("replay_status") == "pending"
        ),
        None,
    )


def complete_map_replay(dispute_id):
    rows = _read()
    target = next(
        (row for row in rows if row["dispute_id"] == dispute_id), None
    )
    if target is None:
        raise KeyError(f"Dispute not found: {dispute_id}")
    if target.get("replay_status") != "pending":
        raise ValueError("Dispute has no pending map replay")
    timestamp = _now()
    target["replay_status"] = "complete"
    target["history"] += f";replay_complete:{timestamp}"
    _write(rows)
    return target


def reopen_dispute(dispute_id):
    return _change_status(dispute_id, "open")


def ensure_match_not_blocked(match_id):
    """Reject bracket matches whose progression depends on an open dispute."""
    open_disputes = {
        row["match_id"]
        for row in _read()
        if (
            row["status"] in {"open", "under_review"}
            or row.get("replay_status") == "pending"
        )
    }
    if not open_disputes:
        return

    from modules.bracket import get_bracket

    bracket_matches = get_bracket()["matches"]
    matches_by_id = {row["match_id"]: row for row in bracket_matches}
    target_id = str(match_id)

    for disputed_id in open_disputes:
        visited = set()
        pending = [disputed_id]
        while pending:
            current_id = pending.pop()
            if current_id in visited:
                continue
            visited.add(current_id)
            current = matches_by_id.get(current_id)
            if current is None:
                continue
            for next_id in (
                current.get("winner_next_match_id"),
                current.get("loser_next_match_id"),
            ):
                if not next_id:
                    continue
                if next_id == target_id:
                    raise ValueError(
                        f"Match {target_id} is blocked by open dispute on {disputed_id}"
                    )
                pending.append(next_id)
