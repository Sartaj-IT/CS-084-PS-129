import math
import sys

import pytest

import main as cli_main
from modules.penalties import apply_cheating_disqualification, reset_penalties
from modules.registration import register_player, register_team
from modules.seeding import (
    assign_manual_seed,
    assign_manual_seeds,
    clear_seeds,
    get_team_seed,
    list_seeds,
    remove_seed,
    seed_by_performance,
    seed_by_ranking,
    validate_seeds,
)


@pytest.fixture(autouse=True)
def isolate_seeding_csv(tmp_path, monkeypatch):
    monkeypatch.setattr("modules.registration.TEAMS_CSV", tmp_path / "teams.csv")
    monkeypatch.setattr("modules.registration.PLAYERS_CSV", tmp_path / "players.csv")
    monkeypatch.setattr("modules.seeding.SEEDS_CSV", tmp_path / "seeds.csv")
    monkeypatch.setattr(
        "modules.penalties.TEAM_PENALTIES_CSV", tmp_path / "team_penalties.csv"
    )
    reset_penalties()
    yield
    reset_penalties()


def _register_eligible_team(team_id: str, name: str, age: int = 20) -> None:
    register_team(team_id, name, "Esports", "Pune")
    for idx in range(5):
        register_player(f"{team_id}_P{idx}", f"Player {idx}", team_id, age, role="main")


def test_assign_manual_seed_and_csv_persistence():
    register_team("T2", "Wolves")
    register_team("T1", "Falcons")

    rec2 = assign_manual_seed("T2", 2)
    rec1 = assign_manual_seed("T1", 1)

    assert rec1["seed"] == 1
    assert rec1["method"] == "manual"
    assert rec2["seed"] == 2
    assert get_team_seed("T1")["seed"] == 1
    assert [row["team_id"] for row in list_seeds()] == ["T1", "T2"]


def test_manual_seed_prevents_duplicates_and_allows_explicit_overwrite():
    register_team("T1", "Falcons")
    register_team("T2", "Wolves")
    assign_manual_seed("T1", 1)

    with pytest.raises(ValueError, match="already has a seed"):
        assign_manual_seed("T1", 3)

    with pytest.raises(ValueError, match="already assigned"):
        assign_manual_seed("T2", 1)

    updated = assign_manual_seed("T1", 3, overwrite=True)
    assert updated["seed"] == 3
    assert assign_manual_seed("T2", 1)["seed"] == 1


def test_manual_seed_rejects_invalid_team_and_seed_values():
    register_team("T1", "Falcons")

    with pytest.raises(ValueError):
        assign_manual_seed("   ", 1)
    with pytest.raises(ValueError):
        assign_manual_seed(None, 1)
    with pytest.raises(KeyError):
        assign_manual_seed("MISSING", 1)
    with pytest.raises(ValueError):
        assign_manual_seed("T1", 0)
    with pytest.raises(ValueError):
        assign_manual_seed("T1", -2)
    with pytest.raises(ValueError):
        assign_manual_seed("T1", True)
    with pytest.raises(ValueError):
        assign_manual_seed("T1", "1")


def test_batch_manual_seeds_atomic_and_contiguous():
    for tid in ("T1", "T2", "T3"):
        register_team(tid, f"Team {tid}")

    # Atomic failure should leave no partial records written
    with pytest.raises(KeyError):
        assign_manual_seeds({"T1": 1, "UNKNOWN": 2})
    assert list_seeds() == []

    with pytest.raises(ValueError, match="contiguous"):
        assign_manual_seeds({"T1": 1, "T2": 3}, contiguous=True)
    assert list_seeds() == []

    result = assign_manual_seeds([("T2", 2), ("T1", 1), ("T3", 3)], contiguous=True)
    assert [row["team_id"] for row in result] == ["T1", "T2", "T3"]

    with pytest.raises(ValueError, match="Duplicate"):
        assign_manual_seeds([("T1", 1), ("T1", 2)])


def test_seed_by_ranking_deterministic_tie_breaking():
    for tid in ("T3", "T1", "T2", "T4"):
        register_team(tid, f"Team {tid}")

    # T2 and T1 tie at 1500 -> T1 before T2 deterministically
    seeded = seed_by_ranking({"T3": 1200, "T2": 1500, "T1": 1500, "T4": 1800})
    assert [(row["seed"], row["team_id"]) for row in seeded] == [
        (1, "T4"),
        (2, "T1"),
        (3, "T2"),
        (4, "T3"),
    ]

    # Lower-is-better rank numbers (1st, 2nd, 3rd)
    ranked_lower = seed_by_ranking(
        [{"team_id": "T2", "rank": 2}, {"team_id": "T1", "rank": 1}],
        higher_is_better=False,
    )
    assert [(row["seed"], row["team_id"]) for row in ranked_lower] == [
        (1, "T1"),
        (2, "T2"),
    ]


def test_seed_by_ranking_rejects_invalid_scores():
    register_team("T1", "Falcons")

    with pytest.raises(ValueError):
        seed_by_ranking({})
    with pytest.raises(ValueError):
        seed_by_ranking({"T1": math.nan})
    with pytest.raises(ValueError):
        seed_by_ranking({"T1": math.inf})
    with pytest.raises(ValueError):
        seed_by_ranking({"T1": True})


def test_seed_by_performance_deterministic_tie_breakers():
    for tid in ("T1", "T2", "T3", "T4"):
        register_team(tid, f"Team {tid}")

    stats = {
        "T1": {"wins": 3, "losses": 1, "draws": 0, "scores_for": 40, "scores_against": 30},
        "T2": {"wins": 3, "losses": 1, "draws": 0, "scores_for": 50, "scores_against": 35},
        "T3": {"wins": 2, "losses": 1, "draws": 1, "scores_for": 30, "scores_against": 28},
        "T4": {"wins": 3, "losses": 1, "draws": 0, "scores_for": 55, "scores_against": 40},
    }
    # T1, T2, T4 all have 9 pts and 0.75 win_rate.
    # T2 diff=+15 (sf=50), T4 diff=+15 (sf=55) -> T4 #1, T2 #2, T1 #3 (+10), T3 #4 (7 pts)
    seeded = seed_by_performance(stats)
    assert [(row["seed"], row["team_id"]) for row in seeded] == [
        (1, "T4"),
        (2, "T2"),
        (3, "T1"),
        (4, "T3"),
    ]


def test_seeding_respects_eligibility_and_disqualification():
    _register_eligible_team("ELIG", "Eligible", age=17)
    register_team("INELIG", "Too Few Players")

    with pytest.raises(ValueError, match="not eligible"):
        assign_manual_seed("INELIG", 1, require_eligible=True)

    # General eligibility passes at age 17, LAN requires 18
    assert assign_manual_seed("ELIG", 1, require_eligible=True)["seed"] == 1
    with pytest.raises(ValueError, match="not eligible"):
        assign_manual_seed("ELIG", 1, require_eligible=True, final_lan=True, overwrite=True)

    apply_cheating_disqualification("ELIG")
    with pytest.raises(ValueError, match="Disqualified"):
        assign_manual_seed("ELIG", 2, overwrite=True)


def test_remove_clear_and_validate_seeds():
    for tid in ("T1", "T2", "T3"):
        register_team(tid, f"Team {tid}")
    assign_manual_seeds({"T1": 1, "T3": 3})

    validation_gap = validate_seeds(["T1", "T2", "T3"], require_contiguous=True)
    assert validation_gap["valid"] is False
    assert len(validation_gap["errors"]) == 2

    assert remove_seed("T3") is True
    assert remove_seed("T3") is False
    assert validate_seeds(["T1"], require_contiguous=True)["valid"] is True

    clear_seeds()
    assert list_seeds() == []


def test_cli_seeding_commands(monkeypatch, capsys):
    register_team("T1", "Falcons")
    register_team("T2", "Wolves")

    monkeypatch.setattr(sys, "argv", ["main.py", "seed-team", "T1", "1"])
    cli_main.main()
    out1 = capsys.readouterr().out
    assert "'team_id': 'T1'" in out1

    monkeypatch.setattr(sys, "argv", ["main.py", "seed-ranking", "T1=1200,T2=1500"])
    cli_main.main()
    out2 = capsys.readouterr().out
    assert "'team_id': 'T2'" in out2

    monkeypatch.setattr(sys, "argv", ["main.py", "list-seeds"])
    cli_main.main()
    out3 = capsys.readouterr().out
    assert "'seed': 1" in out3
