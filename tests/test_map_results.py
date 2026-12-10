import pytest

from modules.disputes import (
    create_dispute,
    get_dispute,
    start_dispute_review,
    uphold_dispute,
)
from modules.groups import generate_groups
from modules.map_results import list_map_results, record_map_result
from modules.matches import create_match, get_match
from modules.penalties import reset_penalties
from modules.registration import register_team
from modules.seeding import assign_manual_seeds
from modules.standings import (
    get_team_standing,
    initialize_standings,
)


@pytest.fixture
def map_result_tournament(tmp_path, monkeypatch):
    paths = {
        "modules.registration.TEAMS_CSV": "teams.csv",
        "modules.registration.PLAYERS_CSV": "players.csv",
        "modules.seeding.SEEDS_CSV": "seeds.csv",
        "modules.groups.GROUPS_CSV": "groups.csv",
        "modules.standings.STANDINGS_CSV": "standings.csv",
        "modules.standings.STANDINGS_MATCHES_CSV": "standings_matches.csv",
        "modules.matches.MATCHES_CSV": "matches.csv",
        "modules.bracket.BRACKET_CSV": "brackets.csv",
        "modules.map_results.MAP_RESULTS_CSV": "map_results.csv",
        "modules.map_results.MATCH_RULE_EVENTS_CSV": "match_rule_events.csv",
        "modules.disputes.DISPUTES_CSV": "disputes.csv",
        "modules.penalties.TEAM_PENALTIES_CSV": "team_penalties.csv",
    }
    for attribute, filename in paths.items():
        monkeypatch.setattr(attribute, tmp_path / filename)
    reset_penalties()
    for index in range(1, 5):
        register_team(f"T{index}", f"Team {index}")
    assign_manual_seeds({f"T{index}": index for index in range(1, 5)})
    generate_groups(group_size=4)
    initialize_standings()
    create_match("GM1", "T1", "T2", stage="group")
    yield
    reset_penalties()


def test_group_series_finalizes_from_two_recorded_map_results(map_result_tournament):
    first = record_map_result("GM1", 1, "T1")
    assert first["series_complete"] is False

    second = record_map_result("GM1", 2, "T2")

    assert second["series_complete"] is True
    assert second["series_score"] == {"team_a": 1, "team_b": 1}
    assert get_match("GM1")["status"] == "completed"
    assert get_team_standing("T1")["draws"] == 1


def test_upheld_group_map_dispute_replays_and_keeps_attempt_history(
    map_result_tournament,
):
    record_map_result("GM1", 1, "T1")
    record_map_result("GM1", 2, "T2")
    dispute = create_dispute(
        "GM1", "T1", "Map one result challenged", map_number=1
    )
    start_dispute_review(dispute["dispute_id"])

    upheld = uphold_dispute(dispute["dispute_id"], "Admin")
    assert upheld["replay_status"] == "pending"
    assert list_map_results("GM1", current_only=True) == []

    record_map_result("GM1", 1, "T2", source="replay")
    replay_result = record_map_result("GM1", 2, "T2", source="replay")

    history = list_map_results("GM1")
    current = list_map_results("GM1", current_only=True)
    assert replay_result["series_score"] == {"team_a": 0, "team_b": 2}
    assert len(history) == 4
    assert [row["attempt"] for row in history if row["map_number"] == 1] == [1, 2]
    assert len(current) == 2
    assert get_match("GM1")["score_a"] == 0
    assert get_match("GM1")["score_b"] == 2
    assert get_team_standing("T2")["wins"] == 1
    assert get_dispute(dispute["dispute_id"])["replay_status"] == "complete"


def test_later_map_without_prior_map_is_rejected(map_result_tournament):
    with pytest.raises(ValueError, match="Next map to record is 1"):
        record_map_result("GM1", 2, "T1")


def test_replay_source_requires_an_upheld_map_dispute(map_result_tournament):
    with pytest.raises(ValueError, match="requires an upheld map dispute"):
        record_map_result("GM1", 1, "T1", source="replay")

