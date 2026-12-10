import pytest

from modules.forfeits import assess_lateness, record_lateness, record_technical_pause
from modules.matches import create_match, get_match
from modules.registration import register_team


@pytest.fixture(autouse=True)
def isolate_match_rule_files(tmp_path, monkeypatch):
    monkeypatch.setattr("modules.registration.TEAMS_CSV", tmp_path / "teams.csv")
    monkeypatch.setattr("modules.registration.PLAYERS_CSV", tmp_path / "players.csv")
    monkeypatch.setattr("modules.matches.MATCHES_CSV", tmp_path / "matches.csv")
    monkeypatch.setattr(
        "modules.forfeits.MATCH_RULE_EVENTS_CSV",
        tmp_path / "match_rule_events.csv",
    )
    monkeypatch.setattr(
        "modules.map_results.MAP_RESULTS_CSV",
        tmp_path / "map_results.csv",
    )
    monkeypatch.setattr(
        "modules.map_results.MATCH_RULE_EVENTS_CSV",
        tmp_path / "match_rule_events.csv",
    )
    register_team("T1", "Team One")
    register_team("T2", "Team Two")


def _create_standalone_match(match_id="M1"):
    return create_match(match_id, "T1", "T2", stage="standalone")


def test_lateness_threshold_boundaries():
    assert assess_lateness(14) == "no_forfeit"
    assert assess_lateness(15) == "map_1_forfeit"
    assert assess_lateness(29) == "map_1_forfeit"
    assert assess_lateness(30) == "series_forfeit"


def test_exactly_thirty_minutes_records_series_forfeit():
    _create_standalone_match()

    result = record_lateness("M1", "T1", 30)

    assert result["event"]["outcome"] == "series_forfeit"
    assert get_match("M1")["forfeit_loser"] == "T1"


def test_exactly_fifteen_minutes_forfeits_map_one_without_finalizing_series():
    _create_standalone_match()

    result = record_lateness("M1", "T1", 15)

    assert result["event"]["outcome"] == "map_1_forfeit"
    assert get_match("M1")["status"] == "scheduled"
    from modules.map_results import list_map_results
    map_result = list_map_results("M1", current_only=True)[0]
    assert map_result["winner_id"] == "T2"
    assert map_result["forfeiting_team_id"] == "T1"


def test_exactly_ten_minute_map_pause_is_allowed():
    _create_standalone_match()

    result = record_technical_pause("M1", 1, 10)

    assert result["map_pause_total"] == "10"
    assert result["outcome"] == "pause_allowed"


def test_pause_duration_over_ten_minutes_forfeits_map():
    _create_standalone_match()

    result = record_technical_pause("M1", 1, 11)

    assert result["outcome"] == "map_forfeit"


def test_fourth_pause_in_series_forfeits_map():
    _create_standalone_match()
    for _ in range(3):
        record_technical_pause("M1", 1, 1)

    result = record_technical_pause("M1", 2, 1)

    assert result["series_pause_number"] == "4"
    assert result["outcome"] == "map_forfeit"


def test_excess_pause_records_map_outcome_when_offender_is_known():
    _create_standalone_match()

    result = record_technical_pause(
        "M1", 1, 11, forfeiting_team_id="T1"
    )

    assert result["map_result"]["map"]["winner_id"] == "T2"
    assert result["map_result"]["map"]["source"] == "pause_forfeit"


def test_excess_pause_without_offender_does_not_invent_map_winner():
    _create_standalone_match()

    result = record_technical_pause("M1", 1, 11)

    assert result["outcome"] == "map_forfeit"
    assert result["map_result"] is None
    with pytest.raises(ValueError, match="unattributed pause forfeit"):
        from modules.map_results import record_map_result

        record_map_result("M1", 2, "T1")

    resolved = record_map_result(
        "M1",
        1,
        "T2",
        source="pause_forfeit",
        forfeiting_team_id="T1",
    )
    assert resolved["map"]["forfeiting_team_id"] == "T1"
    from modules.forfeits import _read_events
    assert _read_events()[0]["team_id"] == "T1"


def test_lateness_rejects_negative_or_fractional_values():
    with pytest.raises(ValueError):
        assess_lateness(-1)
    with pytest.raises(ValueError):
        assess_lateness(15.5)
