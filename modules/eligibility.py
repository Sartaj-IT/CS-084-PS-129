from datetime import datetime

from modules.registration import list_players, list_teams


def check_age_eligibility(age: int, final_lan: bool = False) -> bool:
    """Check the general or final-LAN minimum age for a player."""
    try:
        age = int(age)
    except (TypeError, ValueError):
        return False
    minimum_age = 18 if final_lan else 16
    return age >= minimum_age


def check_team_eligibility(team_id: str, final_lan: bool = False) -> dict:
    """Validate a team's eligible main roster and substitute roster."""
    team_id = str(team_id)
    team = next((row for row in list_teams() if row["team_id"] == team_id), None)
    if team is None:
        return {"team_id": team_id, "eligible": False, "reason": "Team not found"}
    players = list_players(team_id)
    eligible_main_count = sum(
        1 for player in players
        if player.get("eligible", "true").lower() != "false"
        and player.get("role", "main") == "main"
        and check_age_eligibility(player["age"], final_lan)
    )
    substitutes = [
        player for player in players
        if player.get("role", "main") == "substitute"
    ]
    if eligible_main_count < 5:
        eligible = False
        reason = "Team has fewer than 5 eligible players and forfeits remaining matches"
    elif len(substitutes) > 2:
        eligible = False
        reason = "Team has more than 2 substitutes"
    else:
        eligible = True
        reason = "Meets roster eligibility requirements"
    return {"team_id": team_id, "eligible": eligible,
            "eligible_players": eligible_main_count,
            "substitutes": len(substitutes),
            "reason": reason}


def check_player_eligibility(player_id: str, final_lan: bool = False) -> dict:
    """Check a single player's registration and age eligibility."""
    player = next((row for row in list_players()
                   if row["player_id"] == str(player_id)), None)
    if player is None:
        return {"player_id": str(player_id), "eligible": False, "reason": "Player not found"}
    eligible = check_age_eligibility(player["age"], final_lan)
    return {"player_id": str(player_id), "eligible": eligible,
            "reason": ("Age within allowed range" if eligible
                       else ("Player must be at least 18 for the final LAN"
                             if final_lan else "Player must be at least 16"))}


def roster_is_locked(team_id: str) -> bool:
    team = next((row for row in list_teams() if row["team_id"] == str(team_id)), None)
    if team is None:
        raise KeyError("Team does not exist")
    return str(team.get("roster_locked", "false")).lower() == "true"


def lock_roster(team_id: str) -> dict:
    """Lock a team roster when the tournament starts."""
    from modules.registration import TEAMS_CSV, TEAM_FIELDS, _read, _write
    rows = _read(TEAMS_CSV)
    for row in rows:
        if row["team_id"] == str(team_id):
            row["roster_locked"] = "true"
            _write(TEAMS_CSV, TEAM_FIELDS, rows)
            return row
    raise KeyError("Team does not exist")


def request_substitute_swap(team_id: str, requested_at: datetime,
                            swap_scheduled_at: datetime) -> dict:
    """Validate and record a substitute swap with 24-hour notice."""
    if not isinstance(requested_at, datetime) or not isinstance(swap_scheduled_at, datetime):
        raise ValueError("Swap times must be datetime values")
    if roster_is_locked(team_id):
        raise ValueError("Roster changes are locked")
    if (swap_scheduled_at - requested_at).total_seconds() < 24 * 60 * 60:
        raise ValueError("Substitute swap requires at least 24 hours of notice")

    from modules.registration import TEAMS_CSV, TEAM_FIELDS, _read, _write
    rows = _read(TEAMS_CSV)
    for row in rows:
        if row["team_id"] == str(team_id):
            swaps = int(row.get("substitute_swaps", "0"))
            if swaps >= 2:
                raise ValueError("Team has reached the maximum of 2 substitute swaps")
            row["substitute_swaps"] = str(swaps + 1)
            _write(TEAMS_CSV, TEAM_FIELDS, rows)
            return {"team_id": str(team_id), "swap_number": swaps + 1,
                    "swap_scheduled_at": swap_scheduled_at.isoformat()}
    raise KeyError("Team does not exist")

