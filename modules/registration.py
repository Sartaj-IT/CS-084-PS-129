import csv
import re
from datetime import datetime
from pathlib import Path

from config import PLAYERS_CSV, TEAMS_CSV


TEAM_FIELDS = [
    "team_id", "team_name", "sport", "city", "registered",
    "roster_locked", "substitute_swaps", "organisation",
]
PLAYER_FIELDS = [
    "player_id", "player_name", "team_id", "age", "eligible",
    "role",
]


def parse_whole_age(value, field_name: str = "Age") -> int:
    """Parse an integer age without truncating fractional or boolean input."""
    if isinstance(value, bool):
        raise ValueError(f"{field_name} must be a whole number")
    if isinstance(value, int):
        return value
    if isinstance(value, str) and re.fullmatch(r"[+-]?\d+", value.strip()):
        return int(value.strip())
    raise ValueError(f"{field_name} must be a whole number")


def _ensure_file(path: Path, fields: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if not path.exists():
        with path.open("w", newline="", encoding="utf-8") as handle:
            csv.DictWriter(handle, fieldnames=fields).writeheader()


def _read(path: Path) -> list[dict]:
    _ensure_file(path, TEAM_FIELDS if path.name == "teams.csv" else PLAYER_FIELDS)
    with path.open("r", newline="", encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def _write(path: Path, fields: list[str], rows: list[dict]) -> None:
    _ensure_file(path, fields)
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


def register_team(team_id: str, team_name: str = None, sport: str = "",
                  city: str = "", organisation: str = "", **kwargs) -> dict:
    """Register a team and return its CSV record."""
    if team_name is None:
        team_name = kwargs.pop("name", "")
    team_name = team_name or kwargs.pop("team", "")
    team_id = str(team_id).strip()
    team_name = str(team_name).strip()
    if not team_id or not team_name:
        raise ValueError("Team ID and team name are required")

    rows = _read(TEAMS_CSV)
    if any(row["team_id"] == team_id for row in rows):
        raise ValueError("Team ID already exists")
    record = {
        "team_id": team_id,
        "team_name": team_name,
        "sport": str(sport).strip(),
        "city": str(city).strip(),
        "registered": "true",
        "roster_locked": "false",
        "substitute_swaps": "0",
        "organisation": str(organisation).strip(),
    }
    rows.append(record)
    _write(TEAMS_CSV, TEAM_FIELDS, rows)
    return record


def register_player(player_id: str, player_name: str = None, team_id: str = "",
                    age: int = 0, role: str = "main", **kwargs) -> dict:
    """Register a player, preventing membership in more than one team."""
    if player_name is None:
        player_name = kwargs.pop("name", "")
    team_id = str(team_id or kwargs.pop("team", "")).strip()
    player_id = str(player_id).strip()
    player_name = str(player_name).strip()
    if not player_id or not player_name or not team_id:
        raise ValueError("Player ID, player name, and team ID are required")

    teams = _read(TEAMS_CSV)
    team = next((row for row in teams if row["team_id"] == team_id), None)
    if team is None:
        raise KeyError("Team does not exist")
    if str(team.get("roster_locked", "false")).lower() == "true":
        raise ValueError("Roster changes are locked")

    rows = _read(PLAYERS_CSV)
    existing = next((row for row in rows if row["player_id"] == player_id), None)
    if existing is not None:
        if existing["team_id"] != team_id:
            raise ValueError("A player can belong to only one team")
        raise ValueError("Player ID already exists")
    if not isinstance(role, str) or role.lower().strip() not in {"main", "substitute"}:
        raise ValueError("Player role must be 'main' or 'substitute'")
    age = parse_whole_age(age)
    if age < 16:
        raise ValueError("Players must be at least 16 years old")

    team_players = [
        row for row in rows
        if row["team_id"] == team_id
    ]
    normalized_role = role.lower().strip()
    role_count = sum(
        1 for row in team_players
        if row.get("role", "main") == normalized_role
    )
    if normalized_role == "main" and role_count >= 5:
        raise ValueError("A team can have at most 5 main players")
    if normalized_role == "substitute" and role_count >= 2:
        raise ValueError("A team can have at most 2 substitutes")

    record = {
        "player_id": player_id,
        "player_name": player_name,
        "team_id": team_id,
        "age": str(age),
        "eligible": "true",
        "role": normalized_role,
    }
    rows.append(record)
    _write(PLAYERS_CSV, PLAYER_FIELDS, rows)
    return record


def get_team(team_id: str) -> dict | None:
    return next((row for row in _read(TEAMS_CSV) if row["team_id"] == str(team_id)), None)


def get_player(player_id: str) -> dict | None:
    return next((row for row in _read(PLAYERS_CSV) if row["player_id"] == str(player_id)), None)


def list_teams() -> list[dict]:
    return _read(TEAMS_CSV)


def list_players(team_id: str = None) -> list[dict]:
    rows = _read(PLAYERS_CSV)
    if team_id is not None:
        rows = [row for row in rows if row["team_id"] == str(team_id)]
    return rows

