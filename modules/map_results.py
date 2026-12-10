"""Append-only map outcomes with attempts retained for dispute auditability."""

import csv
from datetime import datetime, timezone
from pathlib import Path

from config import MAP_RESULTS_CSV, MATCH_RULE_EVENTS_CSV


MAP_RESULT_FIELDS = [
    "match_id",
    "map_number",
    "attempt",
    "team_a",
    "team_b",
    "winner_id",
    "forfeiting_team_id",
    "source",
    "status",
    "recorded_at",
]
VALID_SOURCES = {"played", "lateness_forfeit", "pause_forfeit", "replay"}


def _read() -> list[dict]:
    path: Path = MAP_RESULTS_CSV
    if not path.exists():
        return []
    with path.open("r", newline="", encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle))
    for row in rows:
        row["map_number"] = int(row["map_number"])
        row["attempt"] = int(row["attempt"])
    return rows


def _write(rows: list[dict]) -> None:
    path: Path = MAP_RESULTS_CSV
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(path.suffix + ".tmp")
    with temp.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=MAP_RESULT_FIELDS)
        writer.writeheader()
        writer.writerows(rows)
    temp.replace(path)


def _read_rule_events() -> list[dict]:
    path: Path = MATCH_RULE_EVENTS_CSV
    if not path.exists():
        return []
    with path.open("r", newline="", encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def _write_rule_events(rows: list[dict]) -> None:
    path: Path = MATCH_RULE_EVENTS_CSV
    if not rows:
        return
    fields = [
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
    temp = path.with_suffix(path.suffix + ".tmp")
    with temp.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)
    temp.replace(path)


def list_map_results(
    match_id: str | None = None,
    *,
    current_only: bool = False,
) -> list[dict]:
    rows = _read()
    if match_id is not None:
        rows = [row for row in rows if row["match_id"] == str(match_id)]
    if current_only:
        rows = [row for row in rows if row["status"] == "current"]
    return rows


def prepare_group_map_replay(match_id: str, map_number: int) -> list[dict]:
    """Supersede the disputed group map and later maps before an actual replay."""
    from modules.bracket import BRACKET_CSV, list_bracket_matches
    from modules.matches import get_match

    match = get_match(match_id)
    if match["stage"] != "group":
        raise ValueError("Safe map replay is currently supported for group matches only")
    if match["status"] not in {"completed", "forfeited", "walkover"}:
        raise ValueError("Only finalized group matches can be replayed")
    if BRACKET_CSV.exists() and list_bracket_matches():
        raise ValueError(
            "Group replay is blocked after bracket generation because qualifiers may change"
        )

    rows = _read()
    current = [
        row for row in rows
        if row["match_id"] == str(match_id)
        and row["status"] == "current"
        and row["map_number"] == map_number
    ]
    if not current:
        raise ValueError(
            "This match has no persisted result for the disputed map; replay was not started"
        )

    for row in rows:
        if (
            row["match_id"] == str(match_id)
            and row["status"] == "current"
            and row["map_number"] >= map_number
        ):
            row["status"] = "superseded"
    _write(rows)
    return [
        row for row in rows
        if row["match_id"] == str(match_id)
    ]


def _snapshot(paths: list[Path]) -> dict[Path, bytes | None]:
    return {
        path: path.read_bytes() if path.exists() else None
        for path in paths
    }


def _restore(snapshots: dict[Path, bytes | None]) -> None:
    for path, content in snapshots.items():
        if content is None:
            path.unlink(missing_ok=True)
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(content)


def _series_complete(match: dict, score_a: int, score_b: int) -> bool:
    if match["stage"] == "group":
        return score_a + score_b == 2
    if match["stage"] != "bracket":
        return False
    if match.get("match_id") == "GF1":
        return score_a >= 2 or score_b >= 3
    return score_a >= 2 or score_b >= 2


def _update_replayed_group_match(match_id: str, score_a: int, score_b: int) -> None:
    from modules.matches import (
        MATCHES_CSV,
        MATCH_FIELDS,
        _atomic_write_raw,
        _normalize_row,
        _read_raw,
        _to_csv_row,
    )
    from modules.standings import correct_group_match_result

    correct_group_match_result(match_id, score_a, score_b)
    matches = [
        _normalize_row(row) for row in _read_raw(MATCHES_CSV)
    ]
    target = next((row for row in matches if row["match_id"] == match_id), None)
    if target is None:
        raise KeyError(f"Match does not exist: {match_id}")
    target.update({
        "score_a": score_a,
        "score_b": score_b,
        "winner_id": (
            target["team_a"] if score_a > score_b
            else target["team_b"] if score_b > score_a
            else ""
        ),
        "loser_id": (
            target["team_b"] if score_a > score_b
            else target["team_a"] if score_b > score_a
            else ""
        ),
        "is_draw": score_a == score_b,
        "result_type": "normal",
        "forfeit_loser": "",
        "status": "completed",
        "notes": f"Result corrected after replay of {match_id}",
        "updated_at": datetime.now(timezone.utc).isoformat(),
    })
    _atomic_write_raw(MATCHES_CSV, [_to_csv_row(row) for row in matches])


def record_map_result(
    match_id: str,
    map_number: int,
    winner_id: str,
    *,
    forfeiting_team_id: str | None = None,
    source: str = "played",
) -> dict:
    """Record a map and finalize/correct a series only when its format is complete."""
    from modules.matches import MATCHES_CSV, get_match, record_match_result

    if isinstance(map_number, bool) or not isinstance(map_number, int) or map_number < 1:
        raise ValueError("map_number must be a positive integer")
    if source not in VALID_SOURCES:
        raise ValueError(f"source must be one of {sorted(VALID_SOURCES)}")

    match = get_match(match_id)
    winner = str(winner_id).strip()
    if winner not in {match["team_a"], match["team_b"]}:
        raise ValueError("Map winner must be a participant in the match")
    forfeiter = (
        None if forfeiting_team_id is None
        else str(forfeiting_team_id).strip()
    )
    if forfeiter is not None:
        if forfeiter not in {match["team_a"], match["team_b"]}:
            raise ValueError("Forfeiting team must be a match participant")
        if forfeiter == winner:
            raise ValueError("The map winner cannot be the forfeiting team")
        if source not in {"lateness_forfeit", "pause_forfeit"}:
            raise ValueError("Forfeiting team requires a map-forfeit source")
    elif source in {"lateness_forfeit", "pause_forfeit"}:
        raise ValueError("Map-forfeit source requires a forfeiting team")

    from modules.disputes import get_pending_map_replay

    pending_replay = get_pending_map_replay(match_id)
    if pending_replay is not None and source != "replay":
        raise ValueError("An upheld dispute requires the result to be marked as a replay")
    if pending_replay is None and source == "replay":
        raise ValueError("Replay source requires an upheld map dispute")
    if match["status"] not in {"scheduled", "completed", "forfeited", "walkover"}:
        raise ValueError("Match is not in a state that accepts map results")
    if match["status"] != "scheduled" and pending_replay is None:
        raise ValueError("Finalized match accepts map results only during an upheld replay")
    if pending_replay is not None and match["stage"] != "group":
        raise ValueError("Only group-stage map replays are supported safely")

    max_map = (
        2 if match["stage"] == "group"
        else 4 if match.get("match_id") == "GF1"
        else 3 if match["stage"] == "bracket"
        else None
    )
    if max_map is not None and map_number > max_map:
        raise ValueError(f"map_number cannot exceed {max_map} for this match")

    rule_events = _read_rule_events()
    unassigned_forfeits = [
        event for event in rule_events
        if event["match_id"] == str(match_id)
        and event["event_type"] == "pause"
        and event["outcome"] == "map_forfeit"
        and not event.get("team_id")
    ]
    if unassigned_forfeits:
        pending = unassigned_forfeits[0]
        pending_map = int(pending["map_number"])
        if (
            map_number != pending_map
            or source != "pause_forfeit"
            or forfeiter is None
        ):
            raise ValueError(
                f"Map {pending_map} has an unattributed pause forfeit; "
                "record its official forfeiting team before continuing"
            )

    rows = _read()
    match_rows = [row for row in rows if row["match_id"] == str(match_id)]
    current_numbers = {
        row["map_number"] for row in match_rows if row["status"] == "current"
    }
    if pending_replay is None:
        expected = max(current_numbers, default=0) + 1
    else:
        replay_start = int(pending_replay["map_number"])
        expected = next(
            (
                number for number in range(replay_start, (max_map or replay_start) + 1)
                if number not in current_numbers
            ),
            None,
        )
    if map_number != expected:
        raise ValueError(f"Next map to record is {expected}, not {map_number}")
    if any(
        row["map_number"] == map_number and row["status"] == "current"
        for row in match_rows
    ):
        raise ValueError(f"Map {map_number} already has a current result")

    attempt = max(
        (row["attempt"] for row in match_rows if row["map_number"] == map_number),
        default=0,
    ) + 1
    record = {
        "match_id": str(match_id),
        "map_number": map_number,
        "attempt": attempt,
        "team_a": match["team_a"],
        "team_b": match["team_b"],
        "winner_id": winner,
        "forfeiting_team_id": forfeiter or "",
        "source": source,
        "status": "current",
        "recorded_at": datetime.now(timezone.utc).isoformat(),
    }
    candidate_rows = rows + [record]
    current_rows = [
        row for row in candidate_rows
        if row["match_id"] == str(match_id) and row["status"] == "current"
    ]
    score_a = sum(row["winner_id"] == match["team_a"] for row in current_rows)
    score_b = sum(row["winner_id"] == match["team_b"] for row in current_rows)
    complete = _series_complete(match, score_a, score_b)
    if match["stage"] == "group":
        complete = complete and len(current_rows) == 2

    from modules.standings import _matches_path, _standings_path

    snapshots = _snapshot([
        Path(MAP_RESULTS_CSV),
        MATCHES_CSV,
        _matches_path(),
        _standings_path(),
    ])
    if match["stage"] == "bracket":
        from modules.bracket import BRACKET_CSV

        snapshots[BRACKET_CSV] = (
            BRACKET_CSV.read_bytes() if BRACKET_CSV.exists() else None
        )
    if pending_replay is not None:
        from modules.disputes import DISPUTES_CSV

        snapshots[Path(DISPUTES_CSV)] = (
            Path(DISPUTES_CSV).read_bytes()
            if Path(DISPUTES_CSV).exists() else None
        )
    if unassigned_forfeits:
        snapshots[Path(MATCH_RULE_EVENTS_CSV)] = (
            Path(MATCH_RULE_EVENTS_CSV).read_bytes()
            if Path(MATCH_RULE_EVENTS_CSV).exists() else None
        )

    try:
        if complete:
            if pending_replay is not None:
                _update_replayed_group_match(match_id, score_a, score_b)
            else:
                record_match_result(
                    match_id,
                    score_a=score_a,
                    score_b=score_b,
                    stage=match["stage"],
                    notes="Series result assembled from recorded map outcomes",
                )
        _write(candidate_rows)
        if unassigned_forfeits:
            unassigned_forfeits[0]["team_id"] = forfeiter
            _write_rule_events(rule_events)
        if complete and pending_replay is not None:
            from modules.disputes import complete_map_replay

            complete_map_replay(pending_replay["dispute_id"])
    except Exception:
        _restore(snapshots)
        raise

    return {
        "map": record,
        "series_score": {"team_a": score_a, "team_b": score_b},
        "series_complete": complete,
    }
