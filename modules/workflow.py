"""Data-driven checks for the tournament's required stage order."""

from modules.registration import list_teams


WORKFLOW_STAGES = (
    "eligibility",
    "seeding",
    "groups",
    "group_results",
    "bracket",
    "penalties",
    "disputes",
    "placement",
    "payout",
)


def get_workflow_status() -> dict[str, dict]:
    """Report which stages are ready from the currently persisted CSV records."""
    from modules.bracket import get_bracket, validate_bracket
    from modules.disputes import list_disputes
    from modules.eligibility import check_team_eligibility
    from modules.groups import list_groups
    from modules.penalties import is_cheating_disqualified
    from modules.seeding import list_seeds
    from modules.standings import get_group_progression

    teams = list_teams()
    active_team_ids = {
        row["team_id"]
        for row in teams
        if not is_cheating_disqualified(row["team_id"])
    }

    eligibility_errors = []
    for team in teams:
        team_id = team["team_id"]
        if is_cheating_disqualified(team_id):
            continue
        if str(team.get("roster_locked", "false")).lower() != "true":
            eligibility_errors.append(f"{team_id}: roster is not locked")
            continue
        result = check_team_eligibility(team_id, auto_forfeit=False)
        if not result["eligible"]:
            eligibility_errors.append(f"{team_id}: {result['reason']}")
    eligibility_ready = bool(teams) and not eligibility_errors

    seeded_ids = {row["team_id"] for row in list_seeds()}
    seeding_ready = eligibility_ready and active_team_ids.issubset(seeded_ids)

    group_records = list_groups(include_byes=False)
    grouped_ids = [
        row["team_id"]
        for members in group_records.values()
        for row in members
    ]
    groups_ready = (
        seeding_ready
        and len(grouped_ids) == len(set(grouped_ids))
        and set(grouped_ids) == active_team_ids
    )

    progression = None
    group_result_error = ""
    if groups_ready:
        try:
            progression = get_group_progression()
        except ValueError as exc:
            group_result_error = str(exc)
    group_results_ready = groups_ready and progression is not None

    bracket = get_bracket()
    bracket_validation = validate_bracket()
    bracket_ready = (
        group_results_ready
        and bool(bracket["matches"])
        and bracket_validation["valid"]
    )
    open_disputes = [
        row for row in list_disputes()
        if (
            row["status"] in {"open", "under_review"}
            or row.get("replay_status") == "pending"
        )
    ]
    disputes_ready = not open_disputes
    placement_ready = bracket_ready and bracket["complete"] and disputes_ready

    return {
        "eligibility": {
            "ready": eligibility_ready,
            "reason": "; ".join(eligibility_errors),
        },
        "seeding": {
            "ready": seeding_ready,
            "reason": "" if seeding_ready else "Eligible teams must all have seeds",
        },
        "groups": {
            "ready": groups_ready,
            "reason": "" if groups_ready else "Groups must contain each active team once",
        },
        "group_results": {
            "ready": group_results_ready,
            "reason": "" if group_results_ready else (
                group_result_error or "Complete every round-robin fixture first"
            ),
        },
        "bracket": {
            "ready": bracket_ready,
            "reason": "" if bracket_ready else "A valid bracket requires completed groups",
        },
        "penalties": {
            "ready": bracket_ready,
            "reason": "" if bracket_ready else "Bracket stage is not ready",
        },
        "disputes": {
            "ready": disputes_ready,
            "reason": "" if disputes_ready else "Open disputes must be resolved",
        },
        "placement": {
            "ready": placement_ready,
            "reason": "" if placement_ready else (
                "Bracket must be complete and disputes resolved"
            ),
        },
        "payout": {
            "ready": placement_ready,
            "reason": "" if placement_ready else (
                "Placement must be final and disputes resolved"
            ),
        },
    }


def require_stage(stage: str, *, team_id: str | None = None) -> None:
    """Raise a clear error unless the requested downstream stage is ready."""
    if stage not in WORKFLOW_STAGES:
        raise ValueError(f"Unknown workflow stage: {stage}")

    if stage == "placement":
        from modules.bracket import get_bracket
        from modules.penalties import is_cheating_disqualified

        bracket = get_bracket()
        if not bracket["complete"]:
            raise ValueError("Payout statements require a completed bracket")
        if team_id is not None and is_cheating_disqualified(team_id):
            raise ValueError("Disqualified teams cannot receive prize statements")
        return

    status = get_workflow_status()[stage]
    if not status["ready"]:
        raise ValueError(
            f"Workflow stage '{stage}' is blocked: {status['reason']}"
        )
