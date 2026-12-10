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


def check_team_eligibility(
    team_id: str,
    final_lan: bool = False,
    *,
    auto_forfeit: bool = True,
) -> dict:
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
    ineligible_substitutes = [
        player for player in substitutes
        if player.get("eligible", "true").lower() == "false"
        or not check_age_eligibility(player["age"], final_lan)
    ]
    main_count = sum(
        1 for player in players if player.get("role", "main") == "main"
    )
    if main_count > 5:
        eligible = False
        reason = "Team has more than 5 main players"
    elif eligible_main_count < 5:
        eligible = False
        reason = "Team has fewer than 5 eligible players and forfeits remaining matches"
    elif len(substitutes) > 2:
        eligible = False
        reason = "Team has more than 2 substitutes"
    elif ineligible_substitutes:
        eligible = False
        reason = "Team has substitutes who do not meet the age eligibility requirement"
    else:
        eligible = True
        reason = "Meets roster eligibility requirements"
    result = {
        "team_id": team_id,
        "eligible": eligible,
        "eligible_players": eligible_main_count,
        "main_players": main_count,
        "substitutes": len(substitutes),
        "reason": reason,
        "forfeited_matches": [],
    }
    roster_locked = str(team.get("roster_locked", "false")).lower() == "true"
    if (
        auto_forfeit
        and roster_locked
        and eligible_main_count < 5
    ):
        from modules.matches import forfeit_remaining_matches

        result["forfeited_matches"] = forfeit_remaining_matches(team_id)
    return result


def check_player_eligibility(player_id: str, final_lan: bool = False) -> dict:
    """Check a single player's registration and age eligibility."""
    player = next((row for row in list_players()
                   if row["player_id"] == str(player_id)), None)
    if player is None:
        return {"player_id": str(player_id), "eligible": False, "reason": "Player not found"}
    age_eligible = check_age_eligibility(player["age"], final_lan)
    record_eligible = player.get("eligible", "true").lower() != "false"
    eligible = age_eligible and record_eligible
    if eligible:
        reason = "Age within allowed range"
    elif not record_eligible:
        reason = "Player record is marked ineligible"
    elif final_lan:
        reason = "Player must be at least 18 for the final LAN"
    else:
        reason = "Player must be at least 16"
    return {"player_id": str(player_id), "eligible": eligible, "reason": reason}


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
                            swap_scheduled_at: datetime, *,
                            outgoing_substitute_id: str,
                            replacement_player_id: str,
                            replacement_player_name: str,
                            replacement_age: int) -> dict:
    """Replace a team's substitute while enforcing the notice and swap limits."""
    if not isinstance(requested_at, datetime) or not isinstance(swap_scheduled_at, datetime):
        raise ValueError("Swap times must be datetime values")
    if roster_is_locked(team_id):
        raise ValueError("Roster changes are locked")
    try:
        notice_seconds = (swap_scheduled_at - requested_at).total_seconds()
    except TypeError as exc:
        raise ValueError("Swap times must use compatible timezone information") from exc
    if notice_seconds < 24 * 60 * 60:
        raise ValueError("Substitute swap requires at least 24 hours of notice")

    from modules.registration import TEAMS_CSV, TEAM_FIELDS, _read, _write
    from modules.registration import PLAYER_FIELDS, PLAYERS_CSV

    rows = _read(TEAMS_CSV)
    player_rows = _read(PLAYERS_CSV)
    team_row = None
    for row in rows:
        if row["team_id"] == str(team_id):
            team_row = row
            break
    if team_row is None:
        raise KeyError("Team does not exist")

    swaps = int(team_row.get("substitute_swaps", "0"))
    if swaps >= 2:
        raise ValueError("Team has reached the maximum of 2 substitute swaps")

    outgoing_id = str(outgoing_substitute_id).strip()
    replacement_id = str(replacement_player_id).strip()
    replacement_name = str(replacement_player_name).strip()
    if not outgoing_id or not replacement_id or not replacement_name:
        raise ValueError("Current and replacement substitute details are required")
    outgoing = next(
        (row for row in player_rows if row["player_id"] == outgoing_id), None
    )
    if outgoing is None or outgoing["team_id"] != str(team_id):
        raise ValueError("Current substitute must belong to this team")
    if outgoing.get("role", "main") != "substitute":
        raise ValueError("Only a substitute can be replaced")
    if any(row["player_id"] == replacement_id for row in player_rows):
        raise ValueError("Replacement player is already registered")
    try:
        if isinstance(replacement_age, bool):
            raise ValueError
        age = int(replacement_age)
    except (TypeError, ValueError) as exc:
        raise ValueError("Replacement age must be a whole number") from exc
    if age < 16:
        raise ValueError("Players must be at least 16 years old")

    player_rows.remove(outgoing)
    player_rows.append({
        "player_id": replacement_id,
        "player_name": replacement_name,
        "team_id": str(team_id),
        "age": str(age),
        "eligible": "true",
        "role": "substitute",
    })
    team_row["substitute_swaps"] = str(swaps + 1)

    player_snapshot = PLAYERS_CSV.read_bytes() if PLAYERS_CSV.exists() else None
    team_snapshot = TEAMS_CSV.read_bytes() if TEAMS_CSV.exists() else None
    try:
        _write(PLAYERS_CSV, PLAYER_FIELDS, player_rows)
        _write(TEAMS_CSV, TEAM_FIELDS, rows)
    except Exception:
        for path, content in (
            (PLAYERS_CSV, player_snapshot),
            (TEAMS_CSV, team_snapshot),
        ):
            if content is None:
                path.unlink(missing_ok=True)
            else:
                path.write_bytes(content)
        raise

    return {
        "team_id": str(team_id),
        "removed_player_id": outgoing_id,
        "replacement_player_id": replacement_id,
        "swap_number": swaps + 1,
        "swap_scheduled_at": swap_scheduled_at.isoformat(),
    }

