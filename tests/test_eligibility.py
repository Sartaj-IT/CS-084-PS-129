from datetime import datetime, timedelta

import pytest

from modules.registration import register_team, register_player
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


def test_general_minimum_age_is_16():
    assert check_age_eligibility(16) is True
    assert check_age_eligibility(15) is False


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
    for number in range(3):
        register_player(f"S{number}", f"Sub {number}", "T3", 20, role="substitute")

    assert check_team_eligibility("T3")["eligible"] is False


def test_roster_lock_blocks_substitute_swap():
    register_team("T4", "Team Four")
    lock_roster("T4")
    with pytest.raises(ValueError, match="locked"):
        request_substitute_swap(
            "T4", datetime(2026, 1, 1, 12), datetime(2026, 1, 2, 12)
        )


def test_substitute_swap_requires_24_hours_and_is_limited_to_two():
    register_team("T5", "Team Five")
    requested = datetime(2026, 1, 1, 12)
    scheduled = datetime(2026, 1, 2, 12)
    assert request_substitute_swap("T5", requested, scheduled)["swap_number"] == 1
    assert request_substitute_swap("T5", requested, scheduled)["swap_number"] == 2
    with pytest.raises(ValueError, match="maximum"):
        request_substitute_swap("T5", requested, scheduled)

    with pytest.raises(ValueError, match="24 hours"):
        request_substitute_swap(
            "T5",
            datetime(2026, 2, 1, 12),
            datetime(2026, 2, 1, 12) + timedelta(hours=23),
        )


def test_substitute_swap_at_exactly_24_hours_is_allowed():
    register_team("T6", "Team Six")
    requested = datetime(2026, 3, 1, 12)
    scheduled = requested + timedelta(hours=24)
    result = request_substitute_swap("T6", requested, scheduled)
    assert result["swap_number"] == 1


def test_final_lan_counts_only_players_at_least_18():
    register_team("T7", "Team Seven")
    for number in range(4):
        register_player(f"M{number}", f"Main {number}", "T7", 18)
    register_player("YOUNG", "Young Player", "T7", 17)
    result = check_team_eligibility("T7", final_lan=True)
    assert result["eligible"] is False
