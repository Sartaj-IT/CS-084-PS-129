from datetime import datetime, timedelta

import pytest

from modules.registration import register_team, register_player, list_players
from modules.matches import create_match, get_match
from modules.eligibility import (
    check_age_eligibility,
    check_team_eligibility,
    lock_roster,
    request_substitute_swap,
)


@pytest.fixture(autouse=True)
def isolate_csv_files(tmp_path, monkeypatch):
    monkeypatch.setattr("modules.registration.TEAMS_CSV", tmp_path / "teams.csv")
    monkeypatch.setattr("modules.registration.PLAYERS_CSV", tmp_path / "players.csv")
    monkeypatch.setattr("modules.matches.MATCHES_CSV", tmp_path / "matches.csv")
    monkeypatch.setattr("modules.bracket.BRACKET_CSV", tmp_path / "brackets.csv")


def test_general_minimum_age_is_16():
    assert check_age_eligibility(16) is True
    assert check_age_eligibility(15) is False


def test_fractional_age_is_not_truncated_to_meet_minimum_age():
    assert check_age_eligibility(16.9) is False
    assert check_age_eligibility("17.5") is False


def test_final_lan_minimum_age_is_18():
    assert check_age_eligibility(18, final_lan=True) is True
    assert check_age_eligibility(17, final_lan=True) is False


def test_team_needs_five_eligible_players():
    register_team("T1", "Team One")
    for number in range(4):
        register_player(f"P{number}", f"Player {number}", "T1", 20)

    result = check_team_eligibility("T1")
    assert result["eligible"] is False
    assert "fewer than 5" in result["reason"]


def test_team_accepts_five_players_and_two_substitutes():
    register_team("T2", "Team Two")
    for number in range(5):
        register_player(f"M{number}", f"Main {number}", "T2", 20, role="main")
    for number in range(2):
        register_player(f"S{number}", f"Sub {number}", "T2", 20, role="substitute")

    assert check_team_eligibility("T2")["eligible"] is True


def test_team_rejects_more_than_two_substitutes():
    register_team("T3", "Team Three")
    for number in range(5):
        register_player(f"M{number}", f"Main {number}", "T3", 20, role="main")
    for number in range(2):
        register_player(f"S{number}", f"Sub {number}", "T3", 20, role="substitute")

    with pytest.raises(ValueError, match="at most 2 substitutes"):
        register_player("S2", "Sub 2", "T3", 20, role="substitute")
    assert check_team_eligibility("T3")["eligible"] is True


def test_roster_lock_blocks_substitute_swap():
    register_team("T4", "Team Four")
    lock_roster("T4")
    with pytest.raises(ValueError, match="locked"):
        request_substitute_swap(
            "T4",
            datetime(2026, 1, 1, 12),
            datetime(2026, 1, 2, 12),
            outgoing_substitute_id="S0",
            replacement_player_id="S1",
            replacement_player_name="Sub 1",
            replacement_age=20,
        )


def test_substitute_swap_requires_24_hours_and_is_limited_to_two():
    register_team("T5", "Team Five")
    register_player("S0", "Sub 0", "T5", 20, role="substitute")
    requested = datetime(2026, 1, 1, 12)
    scheduled = datetime(2026, 1, 2, 12)
    first = request_substitute_swap(
        "T5", requested, scheduled,
        outgoing_substitute_id="S0",
        replacement_player_id="S1",
        replacement_player_name="Sub 1",
        replacement_age=20,
    )
    second = request_substitute_swap(
        "T5", requested, scheduled,
        outgoing_substitute_id="S1",
        replacement_player_id="S2",
        replacement_player_name="Sub 2",
        replacement_age=20,
    )
    assert first["swap_number"] == 1
    assert second["swap_number"] == 2
    assert [player["player_id"] for player in list_players("T5")] == ["S2"]
    with pytest.raises(ValueError, match="maximum"):
        request_substitute_swap(
            "T5", requested, scheduled,
            outgoing_substitute_id="S2",
            replacement_player_id="S3",
            replacement_player_name="Sub 3",
            replacement_age=20,
        )

    with pytest.raises(ValueError, match="24 hours"):
        request_substitute_swap(
            "T5",
            datetime(2026, 2, 1, 12),
            datetime(2026, 2, 1, 12) + timedelta(hours=23),
            outgoing_substitute_id="S2",
            replacement_player_id="S3",
            replacement_player_name="Sub 3",
            replacement_age=20,
        )


def test_substitute_swap_at_exactly_24_hours_is_allowed():
    register_team("T6", "Team Six")
    register_player("S0", "Sub 0", "T6", 20, role="substitute")
    requested = datetime(2026, 3, 1, 12)
    scheduled = requested + timedelta(hours=24)
    result = request_substitute_swap(
        "T6", requested, scheduled,
        outgoing_substitute_id="S0",
        replacement_player_id="S1",
        replacement_player_name="Sub 1",
        replacement_age=20,
    )
    assert result["swap_number"] == 1
    assert check_team_eligibility("T6")["substitutes"] == 1


def test_substitute_swap_rejects_fractional_replacement_age():
    register_team("T12", "Age Validation")
    register_player("S0", "Sub 0", "T12", 20, role="substitute")
    requested = datetime(2026, 4, 1, 12)

    with pytest.raises(ValueError, match="whole number"):
        request_substitute_swap(
            "T12",
            requested,
            requested + timedelta(hours=24),
            outgoing_substitute_id="S0",
            replacement_player_id="S1",
            replacement_player_name="Sub 1",
            replacement_age=20.5,
        )


def test_final_lan_counts_only_players_at_least_18():
    register_team("T7", "Team Seven")
    for number in range(4):
        register_player(f"M{number}", f"Main {number}", "T7", 18)
    register_player("YOUNG", "Young Player", "T7", 17)
    result = check_team_eligibility("T7", final_lan=True)
    assert result["eligible"] is False


def test_final_lan_requires_substitutes_to_be_at_least_eighteen():
    register_team("T11", "LAN Age Check")
    for number in range(5):
        register_player(f"M{number}", f"Main {number}", "T11", 18)
    register_player("YOUNG_SUB", "Young Substitute", "T11", 17, role="substitute")

    result = check_team_eligibility("T11", final_lan=True)

    assert result["eligible"] is False
    assert "substitutes" in result["reason"]


def test_locked_team_below_five_eligible_players_is_auto_forfeited_at_match_creation():
    register_team("T8", "Short Roster")
    register_team("T9", "Opponent")
    for number in range(4):
        register_player(f"M{number}", f"Main {number}", "T8", 20)
    lock_roster("T8")
    create_match("LIVE", "T8", "T9", stage="standalone")

    result = check_team_eligibility("T8")

    assert result["eligible"] is False
    assert result["forfeited_matches"] == []
    assert get_match("LIVE")["status"] == "forfeited"
    assert get_match("LIVE")["forfeit_loser"] == "T8"
