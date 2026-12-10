
import csv
from datetime import datetime
from pathlib import Path

from config import SCHEDULE_CSV
from modules.matches import get_match, update_match_status


FIELDS = [
    "match_id",
    "scheduled_date",
    "scheduled_time",
    "timezone",
    "venue",
    "status",
    "notes",
]


def _read():
    path = Path(SCHEDULE_CSV)
    if not path.exists():
        return []
    with path.open("r", newline="", encoding="utf-8") as file:
        return list(csv.DictReader(file))


def _write(rows):
    path = Path(SCHEDULE_CSV)
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(path.suffix + ".tmp")

    with temp.open("w", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, fieldnames=FIELDS)
        writer.writeheader()
        writer.writerows(rows)

    temp.replace(path)


def schedule_match(
    match_id,
    scheduled_date,
    scheduled_time,
    venue="",
    timezone="Asia/Kolkata",
    notes="",
):
    match = get_match(match_id)

    try:
        datetime.strptime(scheduled_date, "%Y-%m-%d")
    except ValueError:
        raise ValueError("Date must use YYYY-MM-DD format")

    try:
        datetime.strptime(scheduled_time, "%H:%M")
    except ValueError:
        raise ValueError("Time must use HH:MM format")

    rows = _read()

    if any(
        r["match_id"] == match_id and r["status"] != "cancelled"
        for r in rows
    ):
        raise ValueError("This match already has an active schedule")

    if match["status"] != "scheduled":
        raise ValueError("Only scheduled matches can be scheduled")

    for row in rows:
        if row["status"] == "cancelled":
            continue

        same_slot = (
            row["scheduled_date"] == scheduled_date
            and row["scheduled_time"] == scheduled_time
            and row["timezone"] == timezone
        )

        if same_slot and (
            row["venue"] == venue or not venue or not row["venue"]
        ):
            raise ValueError("Venue or time slot conflict")

        if same_slot and {
            match["team_a"], match["team_b"]
        } & {
            get_match(row["match_id"])["team_a"],
            get_match(row["match_id"])["team_b"],
        }:
            raise ValueError("A team already has a match at this time")

    record = {
        "match_id": match_id,
        "scheduled_date": scheduled_date,
        "scheduled_time": scheduled_time,
        "timezone": timezone,
        "venue": str(venue).strip(),
        "status": "scheduled",
        "notes": str(notes).strip(),
    }

    rows.append(record)
    _write(rows)
    return record


def get_schedule(match_id):
    for row in _read():
        if row["match_id"] == match_id:
            return row
    raise KeyError(f"Schedule not found: {match_id}")


def list_schedule(status=None, scheduled_date=None):
    rows = _read()

    if status is not None:
        rows = [r for r in rows if r["status"] == status]

    if scheduled_date is not None:
        rows = [
            r for r in rows
            if r["scheduled_date"] == scheduled_date
        ]

    return sorted(
        rows,
        key=lambda r: (r["scheduled_date"], r["scheduled_time"])
    )


def reschedule_match(
    match_id,
    scheduled_date,
    scheduled_time,
    venue=None,
):
    rows = _read()
    old = next(
        (r for r in rows if r["match_id"] == match_id),
        None,
    )

    if old is None:
        raise KeyError(f"Schedule not found: {match_id}")

    if old["status"] != "scheduled":
        raise ValueError("Only active schedules can be changed")

    old["status"] = "cancelled"
    _write(rows)

    return schedule_match(
        match_id,
        scheduled_date,
        scheduled_time,
        venue if venue is not None else old["venue"],
        old["timezone"],
        old["notes"],
    )


def cancel_schedule(match_id):
    rows = _read()
    target = next(
        (r for r in rows if r["match_id"] == match_id),
        None,
    )

    if target is None:
        raise KeyError(f"Schedule not found: {match_id}")

    if target["status"] != "scheduled":
        raise ValueError("Schedule is already cancelled")

    target["status"] = "cancelled"
    _write(rows)
    return target
