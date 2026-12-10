from datetime import datetime

import pytest

from modules.bracket import (
    advance_bracket_match,
    generate_bracket,
    get_bracket_match,
)
from modules.eligibility import lock_roster
from modules.groups import generate_groups, generate_round_robin_pairings
from modules.penalties import reset_penalties
from modules.prize_distribution import orchestrate_team_payout
from modules.registration import register_player, register_team
from modules.seeding import assign_manual_seeds
from modules.standings import initialize_standings, record_group_match_result
from modules.workflow import get_workflow_status, require_stage


@pytest.fixture
def tournament_data(tmp_path, monkeypatch):
    paths = {
        "modules.registration.TEAMS_CSV": "teams.csv",
        "modules.registration.PLAYERS_CSV": "players.csv",
        "modules.seeding.SEEDS_CSV": "seeds.csv",
        "modules.groups.GROUPS_CSV": "groups.csv",
        "modules.standings.STANDINGS_CSV": "standings.csv",
        "modules.standings.STANDINGS_MATCHES_CSV": "standings_matches.csv",
        "modules.bracket.BRACKET_CSV": "brackets.csv",
        "modules.penalties.TEAM_PENALTIES_CSV": "team_penalties.csv",
        "modules.disputes.DISPUTES_CSV": "disputes.csv",
        "modules.reports.PLAYER_PAYOUTS_CSV": "player_payouts.csv",
        "modules.reports.TEAM_PAYOUT_SUMMARIES_CSV": "team_payout_summaries.csv",
    }
    for attribute, filename in paths.items():
        monkeypatch.setattr(attribute, tmp_path / filename)
    reset_penalties()
    yield tmp_path
    reset_penalties()


def _prepare_group_stage():
    team_ids = []
    for team_number in range(1, 5):
        team_id = f"T{team_number}"
        team_ids.append(team_id)
        register_team(team_id, f"Team {team_number}")
        for player_number in range(1, 6):
            register_player(
                f"{team_id}-P{player_number}",
                f"Player {player_number}",
                team_id,
                20,
            )
        lock_roster(team_id)
    assign_manual_seeds(
        {team_id: seed for seed, team_id in enumerate(team_ids, start=1)}
    )
    generate_groups(group_size=4, num_groups=1)
    initialize_standings()
    return team_ids


def _complete_group_stage():
    pairings = generate_round_robin_pairings()["A"]
    for index, pairing in enumerate(pairings, start=1):
        record_group_match_result(
            f"GROUP-{index}",
            pairing["team_a"],
            pairing["team_b"],
            2,
            0,
            group_name="A",
        )


def test_workflow_gates_bracket_and_payout_until_prior_stages_complete(
    tournament_data,
):
    _prepare_group_stage()

    assert get_workflow_status()["eligibility"]["ready"] is True
    assert get_workflow_status()["groups"]["ready"] is True
    assert get_workflow_status()["group_results"]["ready"] is False
    with pytest.raises(ValueError, match="group_results"):
        require_stage("group_results")
    with pytest.raises(ValueError, match="incomplete"):
        generate_bracket()

    _complete_group_stage()
    require_stage("group_results")
    bracket = generate_bracket()
    assert len(bracket["group_progression"]["A"]["upper"]) == 2
    assert len(bracket["lower_entrants_unrouted"]) == 1
    assert [row["team_id"] for row in bracket["group_eliminated"]] == ["T4"]

    assert get_workflow_status()["bracket"]["ready"] is True
    assert get_workflow_status()["placement"]["ready"] is False
    with pytest.raises(ValueError, match="completed bracket"):
        orchestrate_team_payout(
            "T1",
            100000,
            0,
            {f"T1-P{i}": 10 for i in range(1, 6)},
            datetime(2026, 12, 10),
        )

    first = get_bracket_match("UB-R1-M1")
    advance_bracket_match(
        first["match_id"],
        first["team_a"],
        score_a=2,
        score_b=0,
    )
    final = get_bracket_match("GF1")
    advance_bracket_match(
        "GF1",
        final["team_a"],
        score_a=2,
        score_b=0,
    )
    assert get_workflow_status()["placement"]["ready"] is True

    payout = orchestrate_team_payout(
        "T1",
        100000,
        0,
        {f"T1-P{i}": 10 for i in range(1, 6)},
        datetime(2026, 12, 10),
    )
    assert payout["disqualified"] is False
    assert payout["held"] is False
