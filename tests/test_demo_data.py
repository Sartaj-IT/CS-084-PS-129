import csv

import pytest

from examples.generate_demo_data import generate_demo_data


def _read(path):
    with path.open("r", newline="", encoding="utf-8") as file:
        return list(csv.DictReader(file))


def test_demo_dataset_has_sixteen_teams_and_five_main_players_each(tmp_path):
    teams_path, players_path = generate_demo_data(tmp_path / "demo")

    teams = _read(teams_path)
    players = _read(players_path)
    assert len(teams) == 16
    assert len(players) == 80
    assert {row["team_id"] for row in players} == {
        row["team_id"] for row in teams
    }
    assert all(row["role"] == "main" and int(row["age"]) >= 18 for row in players)


def test_demo_dataset_refuses_to_overwrite_non_empty_directory(tmp_path):
    destination = tmp_path / "demo"
    destination.mkdir()
    (destination / "keep.txt").write_text("preserve", encoding="utf-8")

    with pytest.raises(FileExistsError, match="Refusing to overwrite"):
        generate_demo_data(destination)
