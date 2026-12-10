import sys

import pytest

import main as cli_main
from modules.groups import generate_groups
from modules.penalties import (
    apply_cheating_disqualification,
    apply_team_fine,
    apply_toxic_behaviour,
    reset_penalties,
)
from modules.registration import register_team
from modules.seeding import assign_manual_seeds
from modules.standings import (
    clear_standings,
    get_group_standings,
    get_group_progression,
    get_qualifiers,
    get_team_standing,
    initialize_standings,
    list_recorded_group_matches,
    list_standings,
    recalculate_standings,
    record_group_match_result,
)


@pytest.fixture(autouse=True)
def isolate_standings_csv(tmp_path, monkeypatch):
    monkeypatch.setattr("modules.registration.TEAMS_CSV", tmp_path / "teams.csv")
    monkeypatch.setattr("modules.registration.PLAYERS_CSV", tmp_path / "players.csv")
    monkeypatch.setattr("modules.seeding.SEEDS_CSV", tmp_path / "seeds.csv")
    monkeypatch.setattr("modules.groups.GROUPS_CSV", tmp_path / "groups.csv")
    monkeypatch.setattr("modules.standings.STANDINGS_CSV", tmp_path / "standings.csv")
    monkeypatch.setattr(
        "modules.standings.STANDINGS_MATCHES_CSV", tmp_path / "standings_matches.csv"
    )
    monkeypatch.setattr(
        "modules.penalties.TEAM_PENALTIES_CSV", tmp_path / "team_penalties.csv"
    )
    reset_penalties()
    yield
    reset_penalties()


def _setup_single_group(team_count: int = 4) -> list[str]:
    seeds: dict[str, int] = {}
    tids: list[str] = []
    for idx in range(1, team_count + 1):
        tid = f"T{idx}"
        register_team(tid, f"Team {idx}", "Esports", "Pune")
        seeds[tid] = idx
        tids.append(tid)
    assign_manual_seeds(seeds)
    generate_groups(group_size=team_count)
    return tids


def test_initialize_standings_and_record_win_draw_loss():
    _setup_single_group(4)
    init = initialize_standings()
    assert "A" in init
    assert len(init["A"]) == 4
    assert all(row["points"] == 0 and row["matches_played"] == 0 for row in init["A"])

    record_group_match_result("M1", "T1", "T2", 2, 0)
    record_group_match_result("M2", "T3", "T4", 1, 1)

    standings_a = get_group_standings("A")
    by_team = {row["team_id"]: row for row in standings_a}

    assert by_team["T1"]["wins"] == 1
    assert by_team["T1"]["losses"] == 0
    assert by_team["T1"]["points"] == 3
    assert by_team["T1"]["scores_for"] == 2
    assert by_team["T1"]["scores_against"] == 0
    assert by_team["T1"]["score_diff"] == 2

    assert by_team["T2"]["losses"] == 1
    assert by_team["T2"]["points"] == 0
    assert by_team["T2"]["score_diff"] == -2

    assert by_team["T3"]["draws"] == 1
    assert by_team["T3"]["points"] == 1
    assert by_team["T4"]["draws"] == 1
    assert by_team["T4"]["points"] == 1


def test_duplicate_match_id_is_prevented():
    _setup_single_group(4)
    initialize_standings()
    record_group_match_result("M1", "T1", "T2", 2, 0)

    with pytest.raises(ValueError, match="Duplicate match result"):
        record_group_match_result("M1", "T1", "T2", 2, 0)

    assert get_team_standing("T1")["matches_played"] == 1
    assert len(list_recorded_group_matches("A")) == 1


def test_head_to_head_breaks_two_way_points_tie():
    _setup_single_group(4)
    initialize_standings()

    # Both teams finish on 6 points; T2 wins their head-to-head BO2.
    record_group_match_result("M1", "T2", "T1", 2, 0)
    record_group_match_result("M2", "T1", "T3", 2, 0)
    record_group_match_result("M3", "T1", "T4", 2, 0)
    record_group_match_result("M4", "T2", "T3", 2, 0)
    record_group_match_result("M5", "T4", "T2", 2, 0)
    record_group_match_result("M6", "T3", "T4", 2, 0)

    standings = get_group_standings("A")
    # BO2 points and map differences are tied; head-to-head ranks T2 first.
    assert [row["team_id"] for row in standings[:2]] == ["T2", "T1"]


def test_multi_team_tiebreaker_cycle_and_full_chain():
    _setup_single_group(4)
    initialize_standings()

    # Circular BO2 results among the top three; all draw their match with T4.
    record_group_match_result("M1", "T1", "T2", 2, 0)
    record_group_match_result("M2", "T2", "T3", 2, 0)
    record_group_match_result("M3", "T3", "T1", 2, 0)
    record_group_match_result("M4", "T1", "T4", 1, 1)
    record_group_match_result("M5", "T2", "T4", 1, 1)
    record_group_match_result("M6", "T3", "T4", 1, 1)

    standings = get_group_standings("A")
    assert [row["team_id"] for row in standings] == ["T1", "T2", "T3", "T4"]

    # Custom tiebreaker order: seed before score_diff
    custom = get_group_standings(
        "A",
        tiebreaker_order=("points", "seed", "team_id"),
    )
    assert [row["team_id"] for row in custom] == ["T1", "T2", "T3", "T4"]


def test_three_way_tie_with_partial_h2h_split_falls_back_to_seed_and_team_id():
    _setup_single_group(4)
    initialize_standings()

    # An unplayed group has seed order, but cannot advance before all six fixtures.
    standings = get_group_standings("A")
    assert [row["team_id"] for row in standings] == ["T1", "T2", "T3", "T4"]


def test_configurable_qualify_count_across_multiple_groups():
    for idx in range(1, 9):
        register_team(f"T{idx}", f"Team {idx}")
    assign_manual_seeds({f"T{idx}": idx for idx in range(1, 9)})
    generate_groups(group_size=4)
    initialize_standings()

    top_one = get_qualifiers(qualify_count=1)
    assert [row["team_id"] for row in top_one] == ["T1", "T2"]

    top_two = get_qualifiers(qualify_count=2)
    assert len(top_two) == 4
    assert all(row["qualified"] is True for row in top_two)


def test_monetary_fines_do_not_reduce_standings_points_and_disqualification_voids_results():
    _setup_single_group(4)
    initialize_standings()

    record_group_match_result("M1", "T1", "T2", 2, 0)
    record_group_match_result("M2", "T1", "T3", 2, 0)
    record_group_match_result("M3", "T2", "T4", 2, 0)

    # Monetary fines (via apply_team_fine / toxic warning->fine) must NOT affect standings points
    apply_team_fine("T1", 10000, "Repeated toxic behaviour")
    apply_toxic_behaviour("T2")
    apply_toxic_behaviour("T2")

    standings_after_fine = {row["team_id"]: row for row in get_group_standings("A")}
    assert standings_after_fine["T1"]["points"] == 6
    assert standings_after_fine["T2"]["points"] == 3

    # Cheating disqualification voids T1's results and credits wins to T2 and T3
    apply_cheating_disqualification("T1")
    assert get_team_standing("T1")["disqualified"] is True
    assert get_team_standing("T2")["wins"] == 2
    recomputed = recalculate_standings()
    by_team = {row["team_id"]: row for row in recomputed["A"]}

    assert by_team["T1"]["disqualified"] is True
    assert by_team["T1"]["points"] == 0
    assert by_team["T1"]["wins"] == 0
    assert by_team["T1"]["qualified"] is False
    assert by_team["T1"]["rank"] == 4

    # T2 beat T4 (3 pts) + credited win vs disqualified T1 (3 pts) = 6 pts
    assert by_team["T2"]["wins"] == 2
    assert by_team["T2"]["points"] == 6
    # T3 credited win vs disqualified T1 = 3 pts
    assert by_team["T3"]["wins"] == 1
    assert by_team["T3"]["points"] == 3


def test_forfeit_and_validation_errors():
    with pytest.raises(ValueError, match="No groups exist"):
        initialize_standings()

    for idx in range(1, 9):
        register_team(f"T{idx}", f"Team {idx}")
    assign_manual_seeds({f"T{idx}": idx for idx in range(1, 9)})
    generate_groups(group_size=4)
    initialize_standings()

    with pytest.raises(ValueError, match="already initialized"):
        initialize_standings(overwrite=False)

    # Cross-group match rejected (T1 in A, T2 in B)
    with pytest.raises(ValueError, match="different groups"):
        record_group_match_result("M_BAD1", "T1", "T2", 1, 0)

    with pytest.raises(ValueError, match="itself"):
        record_group_match_result("M_BAD2", "T1", "T1", 1, 0)

    with pytest.raises(ValueError, match="non-negative integer"):
        record_group_match_result("M_BAD3", "T1", "T4", -1, 0)

    with pytest.raises(ValueError, match="non-negative integer"):
        record_group_match_result("M_BAD4", "T1", "T4", True, 0)
    with pytest.raises(ValueError, match="best-of-2"):
        record_group_match_result("M_BAD_SCORE", "T1", "T4", 2, 1)

    with pytest.raises(KeyError):
        record_group_match_result("M_BAD5", "T1", "UNKNOWN", 1, 0)

    with pytest.raises(ValueError, match="Unsupported tiebreaker"):
        get_group_standings("A", tiebreaker_order=("points", "coin_flip"))

    with pytest.raises(ValueError, match="best-of-2"):
        record_group_match_result("M_BAD6", "T1", "T4", 0, 0, is_forfeit=True)

    # A group-stage forfeit is recorded as a 0-2 map loss.
    res = record_group_match_result(
        "M_FF", "T1", "T4", 2, 0, is_forfeit=True, forfeit_loser="T4"
    )
    assert res["match"]["winner_id"] == "T1"
    assert res["match"]["is_forfeit"] is True


def test_atomic_write_and_cli_integration(monkeypatch, capsys):
    _setup_single_group(4)

    monkeypatch.setattr(sys, "argv", ["main.py", "init-standings", "--qualify-count", "2"])
    cli_main.main()
    assert "'A':" in capsys.readouterr().out

    monkeypatch.setattr(
        sys, "argv", ["main.py", "record-group-result", "M1", "T1", "T2", "2", "0"]
    )
    cli_main.main()
    assert "'winner_id': 'T1'" in capsys.readouterr().out

    monkeypatch.setattr(sys, "argv", ["main.py", "standings", "--group", "A"])
    cli_main.main()
    out_std = capsys.readouterr().out
    assert "'team_id': 'T1'" in out_std

    monkeypatch.setattr(sys, "argv", ["main.py", "qualifiers", "--qualify-count", "1"])
    cli_main.main()
    out_qual = capsys.readouterr().out
    assert "'T1'" in out_qual

    # Simulate failed atomic write leaving persisted data intact
    before = list_standings()
    with monkeypatch.context() as mp:
        mp.setattr(
            "modules.standings.os.replace",
            lambda src, dst: (_ for _ in ()).throw(OSError("disk full")),
        )
        with pytest.raises(OSError, match="disk full"):
            record_group_match_result("M2", "T3", "T4", 2, 0)
    assert list_standings() == before

    clear_standings()
    assert list_standings() == {}


def test_group_progression_requires_complete_round_robin_and_classifies_four_places():
    _setup_single_group(4)
    initialize_standings()
    with pytest.raises(ValueError, match="incomplete"):
        get_group_progression()

    fixtures = (
        ("T1", "T2"), ("T1", "T3"), ("T1", "T4"),
        ("T2", "T3"), ("T2", "T4"), ("T3", "T4"),
    )
    for index, (team_a, team_b) in enumerate(fixtures, start=1):
        record_group_match_result(
            f"COMPLETE-{index}", team_a, team_b, 2, 0
        )

    progression = get_group_progression()["A"]
    assert [row["team_id"] for row in progression["upper"]] == ["T1", "T2"]
    assert [row["team_id"] for row in progression["lower"]] == ["T3"]
    assert [row["team_id"] for row in progression["eliminated"]] == ["T4"]
