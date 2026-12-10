import math
import sys

import pytest

import main as cli_main
from modules.groups import generate_groups
from modules.registration import get_team, register_team
from modules.seeding import assign_manual_seeds, seed_by_weighted_score


@pytest.fixture(autouse=True)
def isolate_weighted_seeding_files(tmp_path, monkeypatch):
    monkeypatch.setattr("modules.registration.TEAMS_CSV", tmp_path / "teams.csv")
    monkeypatch.setattr("modules.registration.PLAYERS_CSV", tmp_path / "players.csv")
    monkeypatch.setattr("modules.seeding.SEEDS_CSV", tmp_path / "seeds.csv")
    monkeypatch.setattr("modules.groups.GROUPS_CSV", tmp_path / "groups.csv")


def _register_teams(organisations=None):
    organisations = organisations or {}
    assignments = {}
    for seed in range(1, 17):
        team_id = f"T{seed:02}"
        register_team(
            team_id,
            f"Team {seed}",
            organisation=organisations.get(seed, f"Org {seed}"),
        )
        assignments[team_id] = seed
    assign_manual_seeds(assignments)


def _group_team_ids(result):
    return {
        group_name: [record["team_id"] for record in records]
        for group_name, records in result["groups"].items()
    }


def test_weighted_seed_score_uses_rating_60_percent_and_qualifier_40_percent():
    for team_id in ("T1", "T2", "T3"):
        register_team(team_id, team_id)

    seeded = seed_by_weighted_score(
        {"T1": 100, "T2": 80, "T3": 90},
        {"T1": 50, "T2": 100, "T3": 70},
    )

    assert [(row["team_id"], row["ranking_score"]) for row in seeded] == [
        ("T2", 88.0),
        ("T3", 82.0),
        ("T1", 80.0),
    ]
    assert all(row["method"] == "weighted" for row in seeded)


def test_sixteen_teams_follow_four_group_snake_draft():
    _register_teams()
    result = generate_groups(group_size=4, num_groups=4)

    assert _group_team_ids(result) == {
        "A": ["T01", "T08", "T09", "T16"],
        "B": ["T02", "T07", "T10", "T15"],
        "C": ["T03", "T06", "T11", "T14"],
        "D": ["T04", "T05", "T12", "T13"],
    }
    assert result["organisation_swaps"] == []


def test_same_organisation_teams_are_swapped_to_different_groups():
    _register_teams({1: "North", 8: "North"})
    result = generate_groups(group_size=4, num_groups=4)

    group_by_team = {
        record["team_id"]: group_name
        for group_name, records in result["groups"].items()
        for record in records
    }
    assert group_by_team["T01"] != group_by_team["T08"]
    assert len(result["organisation_swaps"]) == 1


def test_conflict_requiring_two_swaps_is_resolved_without_new_conflicts():
    _register_teams({1: "North", 8: "North", 9: "North"})
    result = generate_groups(group_size=4, num_groups=4)

    assert len(result["organisation_swaps"]) == 2
    organisation_by_team = {
        f"T{seed:02}": " ".join(
            get_team(f"T{seed:02}")["organisation"].split()
        ).casefold()
        for seed in range(1, 17)
    }
    for records in result["groups"].values():
        grouped_organisations = [
            organisation_by_team[record["team_id"]] for record in records
        ]
        assert len(grouped_organisations) == len(set(grouped_organisations))


def test_weighted_seed_rejects_missing_team_scores():
    register_team("T1", "Team One")
    register_team("T2", "Team Two")

    with pytest.raises(ValueError, match="both"):
        seed_by_weighted_score({"T1": 100, "T2": 90}, {"T1": 50})


@pytest.mark.parametrize("invalid", [math.nan, math.inf, True, "bad"])
def test_weighted_seed_rejects_invalid_numeric_inputs(invalid):
    register_team("T1", "Team One")

    with pytest.raises(ValueError):
        seed_by_weighted_score({"T1": invalid}, {"T1": 50})

    with pytest.raises(ValueError):
        seed_by_weighted_score({"T1": 100}, {"T1": invalid})


def test_weighted_seed_rejects_duplicate_team_after_normalization():
    register_team("T1", "Team One")

    with pytest.raises(ValueError, match="Duplicate team ID"):
        seed_by_weighted_score(
            {"T1": 100, " T1 ": 90},
            {"T1": 50, " T1 ": 40},
        )


def test_group_generation_rejects_duplicate_team_input():
    _register_teams()

    with pytest.raises(ValueError, match="Duplicate team ID"):
        generate_groups(team_ids=["T01", "T01"], group_size=2)


def test_conflict_resolution_is_deterministic_between_runs():
    _register_teams({1: "North", 8: "North", 9: "North"})
    first = generate_groups(group_size=4, num_groups=4)
    second = generate_groups(group_size=4, num_groups=4)

    assert _group_team_ids(first) == _group_team_ids(second)
    assert first["organisation_swaps"] == second["organisation_swaps"]


def test_weighted_seed_cli_integration(monkeypatch, capsys):
    register_team("T1", "Team One")
    register_team("T2", "Team Two")
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "main.py",
            "seed-weighted",
            "--ratings",
            "T1=100,T2=80",
            "--qualifier-points",
            "T1=50,T2=100",
        ],
    )

    cli_main.main()
    output = capsys.readouterr().out
    assert "'method': 'weighted'" in output
    assert "'team_id': 'T2'" in output
