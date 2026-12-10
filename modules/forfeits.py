import csv
from datetime import datetime, timezone
from pathlib import Path

from config import MATCH_RULE_EVENTS_CSV
from modules.matches import get_match, record_forfeit


EVENT_FIELDS = [
    "match_id",
    "event_type",
    "team_id",
    "map_number",
    "duration_minutes",
    "series_pause_number",
    "map_pause_total",
    "outcome",
    "recorded_at",
]


def _read_events() -> list[dict]:
    path: Path = MATCH_RULE_EVENTS_CSV
    if not path.exists():
        return []
    with path.open("r", newline="", encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def _write_events(rows: list[dict]) -> None:
    path: Path = MATCH_RULE_EVENTS_CSV
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(path.suffix + ".tmp")
    with temp.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=EVENT_FIELDS)
        writer.writeheader()
        writer.writerows(rows)
    temp.replace(path)


def assess_lateness(minutes_late: int) -> str:
    """Return the assignment outcome for a team's reported lateness."""
    if (
        isinstance(minutes_late, bool)
        or not isinstance(minutes_late, int)
        or minutes_late < 0
    ):
        raise ValueError("Lateness must be a non-negative whole number of minutes")
    if minutes_late >= 30:
        return "series_forfeit"
    if minutes_late >= 15:
        return "map_1_forfeit"
    return "no_forfeit"


def record_lateness(match_id: str, team_id: str, minutes_late: int) -> dict:
    """Record a lateness event and finalize the series at the 30-minute threshold."""
    outcome = assess_lateness(minutes_late)
    match = get_match(match_id)
    cleaned_team = str(team_id).strip()
    if cleaned_team not in {match["team_a"], match["team_b"]}:
        raise ValueError("Late team must participate in the match")
    if match["status"] != "scheduled":
        raise ValueError("Lateness can only be recorded for a scheduled match")

    event = {
        "match_id": str(match_id),
        "event_type": "lateness",
        "team_id": cleaned_team,
        "map_number": "",
        "duration_minutes": str(minutes_late),
        "series_pause_number": "",
        "map_pause_total": "",
        "outcome": outcome,
        "recorded_at": datetime.now(timezone.utc).isoformat(),
    }

    forfeited_match = None
    map_result = None
    if outcome == "series_forfeit":
        forfeited_match = record_forfeit(
            match_id,
            cleaned_team,
            stage=match["stage"],
            group_name=match.get("group_name") or None,
            score_winner=2,
            score_loser=0,
            notes="Series forfeited after 30 minutes of lateness",
        )
    elif outcome == "map_1_forfeit":
        from modules.map_results import record_map_result

        map_winner = (
            match["team_b"] if cleaned_team == match["team_a"]
            else match["team_a"]
        )
        map_result = record_map_result(
            match_id,
            1,
            map_winner,
            forfeiting_team_id=cleaned_team,
            source="lateness_forfeit",
        )
    rows = _read_events()
    rows.append(event)
    _write_events(rows)
    return {
        "event": event,
        "forfeited_match": forfeited_match,
        "map_result": map_result,
    }


def record_technical_pause(
    match_id: str,
    map_number: int,
    duration_minutes: int,
    *,
    forfeiting_team_id: str | None = None,
) -> dict:
    """Track pauses; exceeding 10 minutes per map or 3 per series forfeits that map."""
    match = get_match(match_id)
    if match["status"] != "scheduled":
        raise ValueError("Technical pauses can only be recorded for a scheduled match")
    if forfeiting_team_id is not None:
        forfeiting_team_id = str(forfeiting_team_id).strip()
        if forfeiting_team_id not in {match["team_a"], match["team_b"]}:
            raise ValueError("Forfeiting team must participate in the match")
    if isinstance(map_number, bool) or not isinstance(map_number, int) or map_number < 1:
        raise ValueError("map_number must be a positive integer")
    if (
        isinstance(duration_minutes, bool)
        or not isinstance(duration_minutes, int)
        or duration_minutes < 0
    ):
        raise ValueError("duration_minutes must be a non-negative integer")

    rows = _read_events()
    pause_rows = [
        row for row in rows
        if row["match_id"] == str(match_id) and row["event_type"] == "pause"
    ]
    series_pause_number = len(pause_rows) + 1
    map_pause_total = sum(
        int(row["duration_minutes"])
        for row in pause_rows
        if int(row["map_number"]) == map_number
    ) + duration_minutes
    outcome = (
        "map_forfeit"
        if series_pause_number > 3 or map_pause_total > 10
        else "pause_allowed"
    )
    event = {
        "match_id": str(match_id),
        "event_type": "pause",
        "team_id": forfeiting_team_id or "",
        "map_number": str(map_number),
        "duration_minutes": str(duration_minutes),
        "series_pause_number": str(series_pause_number),
        "map_pause_total": str(map_pause_total),
        "outcome": outcome,
        "recorded_at": datetime.now(timezone.utc).isoformat(),
    }
    map_result = None
    if outcome == "map_forfeit" and forfeiting_team_id is not None:
        from modules.map_results import record_map_result

        map_winner = (
            match["team_b"] if forfeiting_team_id == match["team_a"]
            else match["team_a"]
        )
        map_result = record_map_result(
            match_id,
            map_number,
            map_winner,
            forfeiting_team_id=forfeiting_team_id,
            source="pause_forfeit",
        )
    rows.append(event)
    _write_events(rows)
    return {**event, "map_result": map_result}
