
import csv
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from config import SCHEDULE_CSV
from modules.matches import get_match, update_match_status


FIELDS = [
    "match_id",
    "scheduled_date",
    "scheduled_time",
    "timezone",
    "venue",
    "server",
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


def load_team_regions(path) -> dict[str, str]:
    """Load supplied team regions from a CSV with team_id and region columns."""
    with Path(path).open("r", newline="", encoding="utf-8") as file:
        reader = csv.DictReader(file)
        if not {"team_id", "region"}.issubset(reader.fieldnames or ()):
            raise ValueError("Team-region CSV requires team_id and region columns")
        regions = {}
        for row in reader:
            team_id = str(row.get("team_id", "")).strip()
            region = str(row.get("region", "")).strip()
            if not team_id or not region:
                raise ValueError("Team-region CSV contains a blank team ID or region")
            if team_id in regions:
                raise ValueError(f"Duplicate team region for {team_id}")
            regions[team_id] = region
    return regions


def load_regional_ping_table(path) -> dict[str, dict[str, str]]:
    """Load supplied ping measurements from region, server, ping_ms columns."""
    with Path(path).open("r", newline="", encoding="utf-8") as file:
        reader = csv.DictReader(file)
        required = {"region", "server", "ping_ms"}
        if not required.issubset(reader.fieldnames or ()):
            raise ValueError(
                "Ping CSV requires region, server, and ping_ms columns"
            )
        table: dict[str, dict[str, str]] = {}
        seen = set()
        for row in reader:
            region = str(row.get("region", "")).strip()
            server = str(row.get("server", "")).strip()
            ping = str(row.get("ping_ms", "")).strip()
            if not region or not server or not ping:
                raise ValueError("Ping CSV contains a blank region, server, or ping")
            key = (region, server)
            if key in seen:
                raise ValueError(
                    f"Duplicate ping measurement for {region} on {server}"
                )
            seen.add(key)
            table.setdefault(region, {})[server] = ping
    return table


def _scheduled_utc(row):
    try:
        local_time = datetime.strptime(
            f"{row['scheduled_date']} {row['scheduled_time']}",
            "%Y-%m-%d %H:%M",
        ).replace(tzinfo=ZoneInfo(row["timezone"]))
    except (ValueError, ZoneInfoNotFoundError) as exc:
        raise ValueError(f"Invalid schedule timezone: {row['timezone']}") from exc
    return local_time.astimezone(timezone.utc)


def select_server_by_ping(
    team_a: str,
    team_b: str,
    team_regions: dict[str, str],
    regional_ping_table: dict[str, dict[str, int | float | str | Decimal]],
) -> str:
    """Select the shared server with the lowest average supplied regional ping."""
    try:
        region_a = str(team_regions[team_a]).strip()
        region_b = str(team_regions[team_b]).strip()
        pings_a = regional_ping_table[region_a]
        pings_b = regional_ping_table[region_b]
    except (KeyError, TypeError) as exc:
        raise ValueError("Team regions and ping data are required for both teams") from exc

    common_servers = set(pings_a) & set(pings_b)
    if not common_servers:
        raise ValueError("Ping table has no server data shared by both regions")

    averages = {}
    for server in common_servers:
        try:
            ping_a = Decimal(str(pings_a[server]))
            ping_b = Decimal(str(pings_b[server]))
        except (InvalidOperation, TypeError, ValueError) as exc:
            raise ValueError(f"Invalid ping value for server {server}") from exc
        if (
            not ping_a.is_finite()
            or not ping_b.is_finite()
            or ping_a < 0
            or ping_b < 0
        ):
            raise ValueError(f"Ping values for server {server} must be finite and non-negative")
        averages[server] = (ping_a + ping_b) / Decimal("2")

    return min(common_servers, key=lambda server: (averages[server], str(server)))


def schedule_match(
    match_id,
    scheduled_date,
    scheduled_time,
    venue="",
    timezone="Asia/Kolkata",
    notes="",
    server="",
    team_regions: dict[str, str] | None = None,
    regional_ping_table: dict[str, dict] | None = None,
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
    try:
        ZoneInfo(timezone)
    except ZoneInfoNotFoundError as exc:
        raise ValueError(f"Invalid schedule timezone: {timezone}") from exc

    if any(
        r["match_id"] == match_id and r["status"] != "cancelled"
        for r in rows
    ):
        raise ValueError("This match already has an active schedule")

    if match["status"] != "scheduled":
        raise ValueError("Only scheduled matches can be scheduled")

    if (team_regions is None) != (regional_ping_table is None):
        raise ValueError("Both team regions and regional ping data must be supplied")
    selected_server = str(server).strip()
    if team_regions is not None and regional_ping_table is not None:
        ping_selected = select_server_by_ping(
            match["team_a"], match["team_b"], team_regions, regional_ping_table
        )
        if selected_server and selected_server != ping_selected:
            raise ValueError("Selected server conflicts with the lowest-ping server")
        selected_server = ping_selected

    active_rows = [row for row in rows if row["status"] != "cancelled"]
    daily_count = sum(
        1 for row in active_rows
        if row["scheduled_date"] == scheduled_date
        and row["timezone"] == timezone
    )
    if daily_count >= 8:
        raise ValueError("A maximum of 8 series may be scheduled per day")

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

        existing_match = get_match(row["match_id"])
        if {match["team_a"], match["team_b"]} & {
            existing_match["team_a"], existing_match["team_b"]
        }:
            candidate = {
                "scheduled_date": scheduled_date,
                "scheduled_time": scheduled_time,
                "timezone": timezone,
            }
            separation = abs(
                (_scheduled_utc(candidate) - _scheduled_utc(row)).total_seconds()
            )
            if separation < 60 * 60:
                raise ValueError(
                    "A team must have at least 60 minutes of rest between series"
                )

    record = {
        "match_id": match_id,
        "scheduled_date": scheduled_date,
        "scheduled_time": scheduled_time,
        "timezone": timezone,
        "venue": str(venue).strip(),
        "server": selected_server,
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
        server=old.get("server", ""),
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
