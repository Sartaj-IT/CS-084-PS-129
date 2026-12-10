import sys

import pytest

import main as cli_main
from modules.bracket import (
    BYE_SLOT,
    advance_bracket_match,
    clear_bracket,
    generate_bracket,
    get_bracket,
    get_bracket_match,
    get_team_elimination_status,
    list_bracket_matches,
    record_bracket_match_result,
    reset_bracket,
    validate_bracket,
)
from modules.groups import (
    generate_groups,
    generate_round_robin_pairings,
)
from modules.penalties import apply_cheating_disqualification, reset_penalties
from modules.registration import register_team
from modules.registration import register_player
from modules.eligibility import lock_roster
from modules.seeding import assign_manual_seeds
from modules.standings import initialize_standings, record_group_match_result


@pytest.fixture(autouse=True)
def isolate_bracket_csv(tmp_path, monkeypatch):
    monkeypatch.setattr("modules.registration.TEAMS_CSV", tmp_path / "teams.csv")
    monkeypatch.setattr("modules.registration.PLAYERS_CSV", tmp_path / "players.csv")
    monkeypatch.setattr("modules.seeding.SEEDS_CSV", tmp_path / "seeds.csv")
    monkeypatch.setattr("modules.groups.GROUPS_CSV", tmp_path / "groups.csv")
    monkeypatch.setattr("modules.standings.STANDINGS_CSV", tmp_path / "standings.csv")
    monkeypatch.setattr(
        "modules.standings.STANDINGS_MATCHES_CSV", tmp_path / "standings_matches.csv"
    )
    monkeypatch.setattr("modules.bracket.BRACKET_CSV", tmp_path / "brackets.csv")
    monkeypatch.setattr(
        "modules.penalties.TEAM_PENALTIES_CSV", tmp_path / "team_penalties.csv"
    )
    reset_penalties()
    yield
    reset_penalties()


def _register_and_seed(count: int) -> list[str]:
    seeds: dict[str, int] = {}
    tids: list[str] = []
    for idx in range(1, count + 1):
        tid = f"T{idx}"
        register_team(tid, f"Team {idx}", "Esports", "Pune")
        seeds[tid] = idx
        tids.append(tid)
    assign_manual_seeds(seeds)
    return tids


def _play_bracket_match(match_id: str, winner_id: str):
    match = get_bracket_match(match_id)
    if match_id == "GF1":
        scores = (
            (2, 0) if winner_id == match["team_a"] else (1, 3)
        )
    else:
        scores = (
            (2, 0) if winner_id == match["team_a"] else (0, 2)
        )
    return advance_bracket_match(
        match_id, winner_id, score_a=scores[0], score_b=scores[1]
    )


def test_four_team_bracket_with_upper_champ_winning_gf1():
    tids = _register_and_seed(4)
    bracket = generate_bracket(tids)

    assert len(bracket["upper"]) == 3
    assert len(bracket["lower"]) == 2
    assert len(bracket["grand_final"]) == 2
    assert validate_bracket()["valid"] is True

    # UB R1: (T1 vs T4), (T2 vs T3)
    m1 = get_bracket_match("UB-R1-M1")
    m2 = get_bracket_match("UB-R1-M2")
    assert (m1["team_a"], m1["team_b"]) == ("T1", "T4")
    assert (m2["team_a"], m2["team_b"]) == ("T2", "T3")

    advance_bracket_match("UB-R1-M1", "T1", score_a=2, score_b=0)
    advance_bracket_match("UB-R1-M2", "T2", score_a=2, score_b=1)

    # Losers T4 and T3 drop to LB-R1-M1; winners T1 and T2 meet in UB-R2-M1
    assert get_bracket_match("UB-R2-M1")["status"] == "ready"
    assert get_bracket_match("LB-R1-M1")["status"] == "ready"

    advance_bracket_match("LB-R1-M1", "T3", score_a=0, score_b=2)
    # T4 now has 2 losses -> eliminated
    assert get_team_elimination_status("T4")["eliminated"] is True
    assert get_team_elimination_status("T4")["losses"] == 2

    advance_bracket_match("UB-R2-M1", "T1", score_a=2, score_b=0)
    # T2 drops to LB-R2-M1 vs T3
    lb_final = get_bracket_match("LB-R2-M1")
    assert {lb_final["team_a"], lb_final["team_b"]} == {"T2", "T3"}

    advance_bracket_match("LB-R2-M1", "T2", score_a=2, score_b=1)
    assert get_team_elimination_status("T3")["eliminated"] is True

    # GF1: UB champ T1 vs LB champ T2; T1 wins -> GF2 not_required
    gf1 = get_bracket_match("GF1")
    assert (gf1["team_a"], gf1["team_b"]) == ("T1", "T2")
    result = advance_bracket_match("GF1", "T1", score_a=2, score_b=1)

    assert get_bracket_match("GF2")["status"] == "not_required"
    assert result["bracket"]["complete"] is True
    assert result["bracket"]["champion"] == "T1"
    assert result["bracket"]["runner_up"] == "T2"
    assert get_team_elimination_status("T2")["eliminated"] is True
    assert get_team_elimination_status("T1")["champion"] is True


def test_lower_bracket_champ_wins_after_upper_finalist_map_advantage():
    tids = _register_and_seed(4)
    generate_bracket(tids)

    _play_bracket_match("UB-R1-M1", "T1")
    _play_bracket_match("UB-R1-M2", "T2")
    _play_bracket_match("LB-R1-M1", "T3")
    _play_bracket_match("UB-R2-M1", "T1")
    _play_bracket_match("LB-R2-M1", "T2")

    # Upper finalist starts 1-0; T2 wins three maps and takes the Grand Final.
    advance_bracket_match("GF1", "T2", score_a=1, score_b=3)
    gf2 = get_bracket_match("GF2")
    assert gf2["status"] == "not_required"
    assert get_bracket()["complete"] is True
    assert get_bracket()["champion"] == "T2"
    assert get_team_elimination_status("T1")["eliminated"] is True
    assert get_team_elimination_status("T1")["losses"] == 1


def test_standard_eight_team_bracket_from_group_standings_qualifiers():
    # 16 teams -> 4 groups of 4 -> top 2 qualify per group -> 8-team double elim
    _register_and_seed(16)
    generate_groups(group_size=4)
    initialize_standings(qualify_count=2)

    pairings = generate_round_robin_pairings()
    match_number = 0
    for group_name, group_matches in pairings.items():
        for pairing in group_matches:
            match_number += 1
            record_group_match_result(
                f"GM{match_number}",
                pairing["team_a"],
                pairing["team_b"],
                2,
                0,
                group_name=group_name,
            )

    bracket = generate_bracket(qualify_count=2, use_standings=True)
    assert len(bracket["upper"]) == 7  # 4 + 2 + 1
    assert len(bracket["lower"]) == 6  # 2 + 2 + 1 + 1
    assert len(bracket["grand_final"]) == 2
    assert len(bracket["team_statuses"]) == 8
    assert validate_bracket()["valid"] is True

    # Play all 4 UB R1 matches, then 2 LB R1, 2 UB R2, 2 LB R2, 1 UB R3, 1 LB R3, 1 LB R4, GF1
    for m in list_bracket_matches(bracket="upper", status="ready"):
        _play_bracket_match(m["match_id"], m["team_a"])
    assert validate_bracket()["valid"] is True

    # Play remaining ready matches in deterministic waves until complete
    steps = 0
    while not get_bracket()["complete"]:
        ready = list_bracket_matches(status="ready")
        assert ready, "Deadlock: bracket incomplete with no ready matches"
        if ready[0]["match_id"] == "GF1":
            advance_bracket_match(
                "GF1", ready[0]["team_a"], score_a=2, score_b=0
            )
        else:
            _play_bracket_match(ready[0]["match_id"], ready[0]["team_a"])
        assert validate_bracket()["valid"] is True
        steps += 1
        assert steps < 30

    finished = get_bracket()
    assert finished["complete"] is True
    assert len(finished["eliminated_teams"]) == 7


@pytest.mark.parametrize("team_count", [3, 5, 6, 7])
def test_non_power_of_two_brackets_with_byes_complete_cleanly(team_count):
    tids = _register_and_seed(team_count)
    bracket = generate_bracket(tids)

    assert validate_bracket()["valid"] is True
    bye_matches = list_bracket_matches(status="bye")
    assert len(bye_matches) >= 1

    # Seed 1 gets a first-round bye for 3, 5, 6, 7 teams
    m1 = get_bracket_match("UB-R1-M1")
    assert m1["status"] == "bye"
    assert m1["team_b"] == BYE_SLOT
    assert m1["winner_id"] == "T1"

    steps = 0
    while not get_bracket()["complete"]:
        ready = list_bracket_matches(status="ready")
        assert ready, f"Bracket stuck for {team_count} teams"
        # Alternate winners so lower bracket & grand final paths get exercised
        chosen = ready[0]["team_b"] if steps % 2 == 1 else ready[0]["team_a"]
        if ready[0]["match_id"] == "GF1":
            if chosen == ready[0]["team_a"]:
                advance_bracket_match(
                    "GF1", chosen, score_a=2, score_b=0
                )
            else:
                advance_bracket_match(
                    "GF1", chosen, score_a=1, score_b=3
                )
        else:
            _play_bracket_match(ready[0]["match_id"], chosen)
        assert validate_bracket()["valid"] is True
        steps += 1
        assert steps < 30

    final = get_bracket()
    assert final["complete"] is True
    assert final["champion"] in tids
    assert len(final["eliminated_teams"]) == team_count - 1


def test_invalid_progression_duplicates_and_validation_guards():
    register_team("SINGLE", "Only One")
    assign_manual_seeds({"SINGLE": 1})
    with pytest.raises(ValueError, match="At least 2"):
        generate_bracket(["SINGLE"])

    tids = _register_and_seed(4)
    generate_bracket(tids)

    # Cannot advance a pending match before upstream finishes
    with pytest.raises(ValueError, match="not ready"):
        advance_bracket_match("UB-R2-M1", "T1")

    # Cannot advance conditional GF2 early
    with pytest.raises(ValueError, match="not ready"):
        advance_bracket_match("GF2", "T1")

    # Non-participant winner rejected
    with pytest.raises(ValueError, match="not a participant"):
        advance_bracket_match("UB-R1-M1", "T2")

    # Tie score without forfeit rejected
    with pytest.raises(ValueError, match="tie"):
        record_bracket_match_result("UB-R1-M1", 10, 10)

    # Mismatched winner and scores rejected
    with pytest.raises(ValueError, match="does not match"):
        advance_bracket_match("UB-R1-M1", "T1", score_a=1, score_b=5)

    # Valid advancement works, then duplicate advancement is blocked
    advance_bracket_match("UB-R1-M1", "T1", score_a=2, score_b=0)
    with pytest.raises(ValueError, match="already finalized"):
        advance_bracket_match("UB-R1-M1", "T4")

    # Disqualified team cannot enter new bracket
    apply_cheating_disqualification("T4")
    with pytest.raises(ValueError, match="Disqualified"):
        generate_bracket(tids)


def test_cheating_disqualification_forfeits_ready_bracket_match():
    tids = _register_and_seed(4)
    generate_bracket(tids)

    apply_cheating_disqualification("T1")

    match = get_bracket_match("UB-R1-M1")
    assert match["status"] == "completed"
    assert match["is_forfeit"] is True
    assert match["loser_id"] == "T1"
    assert match["winner_id"] == "T4"


def test_locked_ineligible_team_is_forfeited_when_bracket_match_is_created():
    tids = _register_and_seed(4)
    for player_number in range(4):
        register_player(
            f"T1_P{player_number}",
            f"Player {player_number}",
            "T1",
            20,
        )
    lock_roster("T1")

    generate_bracket(tids)

    first_match = get_bracket_match("UB-R1-M1")
    assert first_match["status"] == "completed"
    assert first_match["is_forfeit"] is True
    assert first_match["winner_id"] == "T4"


def test_reset_clear_atomic_write_and_cli_integration(monkeypatch, capsys):
    tids = _register_and_seed(4)
    for team_id in tids:
        for player_number in range(1, 6):
            register_player(
                f"{team_id}_P{player_number}",
                f"Player {player_number}",
                team_id,
                20,
            )
        lock_roster(team_id)
    generate_groups(group_size=4, num_groups=1)
    initialize_standings()
    for index, pairing in enumerate(
        generate_round_robin_pairings()["A"], start=1
    ):
        record_group_match_result(
            f"CLI-GM{index}",
            pairing["team_a"],
            pairing["team_b"],
            2,
            0,
            group_name="A",
        )

    monkeypatch.setattr(
        sys, "argv", ["main.py", "generate-bracket", "--teams", "T1,T2,T3,T4"]
    )
    cli_main.main()
    assert "'champion': None" in capsys.readouterr().out

    monkeypatch.setattr(
        sys,
        "argv",
        ["main.py", "advance-bracket", "UB-R1-M1", "T1", "--score-a", "2", "--score-b", "0"],
    )
    cli_main.main()
    assert "'winner_id': 'T1'" in capsys.readouterr().out

    monkeypatch.setattr(
        sys, "argv", ["main.py", "show-bracket", "--status", "completed"]
    )
    cli_main.main()
    assert "UB-R1-M1" in capsys.readouterr().out

    # Failed atomic write preserves existing bracket CSV
    before = get_bracket()
    with monkeypatch.context() as mp:
        mp.setattr(
            "modules.bracket.os.replace",
            lambda src, dst: (_ for _ in ()).throw(OSError("io error")),
        )
        with pytest.raises(OSError, match="io error"):
            advance_bracket_match(
                "UB-R1-M2", "T2", score_a=2, score_b=0
            )
    assert get_bracket() == before

    # Reset bracket restores initial ready state
    monkeypatch.setattr(sys, "argv", ["main.py", "reset-bracket"])
    cli_main.main()
    assert "'complete': False" in capsys.readouterr().out
    assert get_bracket_match("UB-R1-M1")["status"] == "ready"
    assert get_bracket_match("UB-R1-M1")["winner_id"] == ""

    clear_bracket()
    assert list_bracket_matches() == []
