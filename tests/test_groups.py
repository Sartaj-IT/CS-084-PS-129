import sys

import pytest

import main as cli_main
from modules.groups import (
    assign_team_to_group,
    clear_groups,
    generate_groups,
    generate_round_robin_pairings,
    get_group,
    get_team_group,
    list_groups,
    validate_groups,
)
from modules.penalties import apply_cheating_disqualification, reset_penalties
from modules.registration import register_player, register_team
from modules.seeding import assign_manual_seeds


@pytest.fixture(autouse=True)
def isolate_group_csv(tmp_path, monkeypatch):
    monkeypatch.setattr("modules.registration.TEAMS_CSV", tmp_path / "teams.csv")
    monkeypatch.setattr("modules.registration.PLAYERS_CSV", tmp_path / "players.csv")
    monkeypatch.setattr("modules.seeding.SEEDS_CSV", tmp_path / "seeds.csv")
    monkeypatch.setattr("modules.groups.GROUPS_CSV", tmp_path / "groups.csv")
    monkeypatch.setattr(
        "modules.penalties.TEAM_PENALTIES_CSV", tmp_path / "team_penalties.csv"
    )
    reset_penalties()
    yield
    reset_penalties()


def _setup_seeded_teams(count: int, *, with_players: bool = False) -> list[str]:
    assignments: dict[str, int] = {}
    team_ids: list[str] = []
    for idx in range(1, count + 1):
        tid = f"T{idx}"
        register_team(tid, f"Team {idx}", "Esports", "Pune")
        if with_players:
            for p_idx in range(5):
                register_player(f"{tid}_P{p_idx}", f"P{p_idx}", tid, 20, role="main")
        assignments[tid] = idx
        team_ids.append(tid)
    assign_manual_seeds(assignments)
    return team_ids


def test_snake_seeding_balanced_groups_default_size_4():
    _setup_seeded_teams(8)
    result = generate_groups()

    assert result["group_size"] == 4
    assert result["num_groups"] == 2
    assert result["total_teams"] == 8
    assert result["total_byes"] == 0

    group_a = [row["team_id"] for row in result["groups"]["A"]]
    group_b = [row["team_id"] for row in result["groups"]["B"]]
    # Snake order: A:1, B:2 | B:3, A:4 | A:5, B:6 | B:7, A:8
    assert group_a == ["T1", "T4", "T5", "T8"]
    assert group_b == ["T2", "T3", "T6", "T7"]
    assert sum(row["seed"] for row in result["groups"]["A"]) == 18
    assert sum(row["seed"] for row in result["groups"]["B"]) == 18


def test_round_robin_pairings_include_each_pair_once():
    _setup_seeded_teams(4)
    generate_groups(group_size=4, num_groups=1)

    pairings = generate_round_robin_pairings("A")["A"]
    pairs = {
        frozenset((item["team_a"], item["team_b"]))
        for item in pairings
        if not item["is_bye"]
    }

    assert len(pairings) == 6
    assert len(pairs) == 6


def test_configurable_group_size_and_deterministic_persistence():
    _setup_seeded_teams(6)
    first = generate_groups(group_size=3)
    second = generate_groups(group_size=3)

    assert first["num_groups"] == 2
    assert [r["team_id"] for r in first["groups"]["A"]] == [
        r["team_id"] for r in second["groups"]["A"]
    ]
    assert [r["team_id"] for r in list_groups()["A"]] == ["T1", "T4", "T5"]
    assert [r["team_id"] for r in get_group("b")] == ["T2", "T3", "T6"]
    assert get_team_group("T4")["group_name"] == "A"


def test_uneven_teams_and_byes_handling():
    _setup_seeded_teams(10)
    without_byes = generate_groups(group_size=4, include_byes=False)
    assert without_byes["num_groups"] == 3
    assert [len(without_byes["groups"][g]) for g in ("A", "B", "C")] == [3, 3, 4]
    assert without_byes["total_byes"] == 0

    with_byes = generate_groups(group_size=4, include_byes=True)
    assert with_byes["total_byes"] == 2
    assert len(list_groups(include_byes=True)["A"]) == 4
    assert len(list_groups(include_byes=False)["A"]) == 3

    pairings = generate_round_robin_pairings("A")
    bye_matches = [item for item in pairings["A"] if item["is_bye"]]
    real_matches = [item for item in pairings["A"] if not item["is_bye"]]
    assert len(bye_matches) == 3  # 3 rounds, 1 bye per round for 3-team group
    assert len(real_matches) == 3  # 3C2 = 3 real matches


def test_every_eligible_team_appears_exactly_once():
    _setup_seeded_teams(4, with_players=True)
    register_team("T5", "Ineligible Team", "Esports", "Delhi")
    register_player("T5_P0", "Solo", "T5", 20, role="main")
    assign_manual_seeds({"T1": 1, "T2": 2, "T3": 3, "T4": 4, "T5": 5})

    with pytest.raises(ValueError, match="not eligible"):
        generate_groups(require_eligible=True, filter_ineligible=False)

    generated = generate_groups(
        group_size=2, require_eligible=True, filter_ineligible=True
    )
    assert generated["total_teams"] == 4
    assigned_ids = [row["team_id"] for row in generated["assignments"]]
    assert sorted(assigned_ids) == ["T1", "T2", "T3", "T4"]
    assert validate_groups(require_eligible=True)["valid"] is True


def test_invalid_inputs_missing_seeds_and_duplicates():
    with pytest.raises(ValueError, match="No seeded teams"):
        generate_groups()

    _setup_seeded_teams(4)
    register_team("UNSEEDED", "No Seed")

    with pytest.raises(ValueError, match="does not have a seed"):
        generate_groups(team_ids=["T1", "UNSEEDED"])

    with pytest.raises(ValueError, match="Duplicate team ID"):
        generate_groups(team_ids=["T1", "T1", "T2"])

    with pytest.raises(KeyError):
        generate_groups(team_ids=["T1", "UNKNOWN"])

    with pytest.raises(ValueError, match="group_size"):
        generate_groups(group_size=1)

    with pytest.raises(ValueError, match="group_size"):
        generate_groups(group_size=True)

    with pytest.raises(ValueError, match="exceed"):
        generate_groups(num_groups=5)

    apply_cheating_disqualification("T4")
    with pytest.raises(ValueError, match="Disqualified"):
        generate_groups()


def test_manual_group_assignment_prevents_duplicates_and_conflicts():
    _setup_seeded_teams(3)
    generate_groups(team_ids=["T1", "T2"], group_size=2)

    with pytest.raises(ValueError, match="already assigned"):
        assign_team_to_group("T1", "B")

    with pytest.raises(ValueError, match="already occupied"):
        assign_team_to_group("T3", "A", slot=1)

    assigned = assign_team_to_group("T3", "A")
    assert assigned["group_name"] == "A"
    assert assigned["slot"] == 3
    assert validate_groups(["T1", "T2", "T3"])["valid"] is True


def test_atomic_write_preserves_existing_groups_on_failure(monkeypatch):
    _setup_seeded_teams(4)
    generate_groups(group_size=2)
    before = list_groups()

    # Failure during validation must not wipe existing groups.csv
    with pytest.raises(ValueError):
        generate_groups(team_ids=["T1", "T1"])
    assert list_groups() == before

    # Simulated write failure during os.replace must preserve existing groups.csv
    def fail_replace(src, dst):
        raise OSError("disk failure")

    monkeypatch.setattr("modules.groups.os.replace", fail_replace)
    with pytest.raises(OSError, match="disk failure"):
        generate_groups(group_size=4)
    assert list_groups() == before


def test_clear_groups_and_cli_integration(monkeypatch, capsys):
    _setup_seeded_teams(4)

    monkeypatch.setattr(sys, "argv", ["main.py", "generate-groups", "--group-size", "2"])
    cli_main.main()
    out_gen = capsys.readouterr().out
    assert "'num_groups': 2" in out_gen

    monkeypatch.setattr(sys, "argv", ["main.py", "list-groups"])
    cli_main.main()
    out_list = capsys.readouterr().out
    assert "'A':" in out_list and "'B':" in out_list

    monkeypatch.setattr(sys, "argv", ["main.py", "get-group", "A"])
    cli_main.main()
    out_get = capsys.readouterr().out
    assert "'T1'" in out_get

    clear_groups()
    assert list_groups() == {}
