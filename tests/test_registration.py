import pytest

from config import TEAMS_CSV, PLAYERS_CSV
from modules.registration import (
    register_team,
    register_player,
    get_team,
    get_player,
)


@pytest.fixture(autouse=True)
def isolate_csv_files(tmp_path, monkeypatch):
    monkeypatch.setattr("modules.registration.TEAMS_CSV", tmp_path / "teams.csv")
    monkeypatch.setattr("modules.registration.PLAYERS_CSV", tmp_path / "players.csv")


def test_register_team():
    team = register_team("T001", "Falcons", "Cricket", "Pune")
    assert team["team_id"] == "T001"
    assert get_team("T001")["team_name"] == "Falcons"


def test_register_duplicate_team():
    register_team("T002", "Wolves")
    with pytest.raises(ValueError):
        register_team("T002", "Different Team")


def test_register_player_for_team():
    register_team("T003", "Stars")
    player = register_player("P001", "Aarav", "T003", 22)
    assert player["age"] == "22"
    assert get_player("P001")["team_id"] == "T003"


def test_player_requires_existing_team():
    with pytest.raises(KeyError):
        register_player("P002", "Riya", "missing", 20)


def test_player_cannot_be_registered_for_multiple_teams():
    register_team("T004", "Team One")
    register_team("T005", "Team Two")
    register_player("P003", "Sam", "T004", 20)
    with pytest.raises(ValueError):
        register_player("P003", "Sam", "T005", 21)


def test_team_id_and_name_must_not_be_blank():
    with pytest.raises(ValueError):
        register_team("", "Team")
    with pytest.raises(ValueError):
        register_team("T006", "  ")


def test_player_age_must_be_positive_whole_number():
    register_team("T007", "Team Seven")
    with pytest.raises(ValueError):
        register_player("P004", "Invalid Age", "T007", 0)
    with pytest.raises(ValueError):
        register_player("P005", "Invalid Age", "T007", "young")
