import sys

import pytest

import main as cli_main
from modules.bracket import (
    generate_bracket,
    get_bracket,
    get_bracket_match,
    get_team_elimination_status,
)
from modules.groups import generate_groups
from modules.matches import (
    clear_matches,
    create_match,
    get_match,
    list_matches,
    record_forfeit,
    record_match_result,
    record_walkover,
    update_match_status,
    validate_match_record,
)
from modules.penalties import apply_cheating_disqualification, reset_penalties
from modules.registration import register_player, register_team
from modules.eligibility import lock_roster
from modules.seeding import assign_manual_seeds
from modules.standings import (
    get_group_standings,
    get_team_standing,
    initialize_standings,
    record_group_match_result,
)


@pytest.fixture(autouse=True)
def isolate_matches_csv(tmp_path, monkeypatch):
    monkeypatch.setattr("modules.registration.TEAMS_CSV", tmp_path / "teams.csv")
    monkeypatch.setattr("modules.registration.PLAYERS_CSV", tmp_path / "players.csv")
    monkeypatch.setattr("modules.seeding.SEEDS_CSV", tmp_path / "seeds.csv")
    monkeypatch.setattr("modules.groups.GROUPS_CSV", tmp_path / "groups.csv")
    monkeypatch.setattr("modules.standings.STANDINGS_CSV", tmp_path / "standings.csv")
    monkeypatch.setattr(
        "modules.standings.STANDINGS_MATCHES_CSV", tmp_path / "standings_matches.csv"
    )
    monkeypatch.setattr("modules.bracket.BRACKET_CSV", tmp_path / "brackets.csv")
    monkeypatch.setattr("modules.matches.MATCHES_CSV", tmp_path / "matches.csv")
    monkeypatch.setattr(
        "modules.penalties.TEAM_PENALTIES_CSV", tmp_path / "team_penalties.csv"
    )
    reset_penalties()
    yield
    reset_penalties()


def _setup_group_stage(count: int = 4, *, with_players: bool = False) -> list[str]:
    seeds: dict[str, int] = {}
    tids: list[str] = []
    for idx in range(1, count + 1):
        tid = f"T{idx}"
        register_team(tid, f"Team {idx}", "Esports", "Pune")
        if with_players:
            for p_idx in range(5):
                register_player(f"{tid}_P{p_idx}", f"P{p_idx}", tid, 20, role="main")
        seeds[tid] = idx
        tids.append(tid)
    assign_manual_seeds(seeds)
    generate_groups(group_size=count)
    initialize_standings(qualify_count=2)
    return tids


def test_group_match_win_loss_draw_updates_standings():
    _setup_group_stage(4)

    scheduled = create_match("GM1", "T1", "T2", stage="group", group_name="A")
    assert scheduled["status"] == "scheduled"

    res1 = record_match_result("GM1", score_a=2, score_b=0)
    assert res1["match"]["status"] == "completed"
    assert res1["match"]["winner_id"] == "T1"
    assert res1["match"]["loser_id"] == "T2"
    assert res1["match"]["is_draw"] is False

    res2 = record_match_result("GM2", "T3", "T4", 1, 1, stage="group")
    assert res2["match"]["is_draw"] is True
    assert res2["match"]["winner_id"] == ""

    assert get_team_standing("T1")["points"] == 3
    assert get_team_standing("T2")["losses"] == 1
    assert get_team_standing("T3")["draws"] == 1
    assert get_team_standing("T4")["points"] == 1
    assert validate_match_record("GM1")["valid"] is True


def test_bracket_progression_upper_lower_and_grand_final_via_matches():
    tids = _setup_group_stage(4)
    generate_bracket(tids)

    # Record UB R1 matches directly using bracket match IDs
    r1 = record_match_result("UB-R1-M1", score_a=2, score_b=0)
    assert r1["match"]["stage"] == "bracket"
    assert r1["match"]["winner_id"] == "T1"

    r2 = record_match_result("UB-R1-M2", score_a=2, score_b=1)
    assert r2["match"]["winner_id"] == "T2"

    # Lower bracket R1 (T4 vs T3) and Upper R2 (T1 vs T2) now ready
    assert get_bracket_match("LB-R1-M1")["status"] == "ready"
    assert get_bracket_match("UB-R2-M1")["status"] == "ready"

    record_match_result("LB-R1-M1", score_a=0, score_b=2)
    assert get_team_elimination_status("T4")["eliminated"] is True

    record_match_result("UB-R2-M1", score_a=2, score_b=0)
    record_match_result("LB-R2-M1", score_a=2, score_b=1)

    # LB champ T2 wins GF1 after overcoming the upper finalist's map advantage.
    record_match_result("GF1", score_a=1, score_b=3)
    assert get_bracket_match("GF2")["status"] == "not_required"
    bracket = get_bracket()
    assert bracket["complete"] is True
    assert bracket["champion"] == "T2"


def test_forfeits_and_walkovers_in_group_and_bracket():
    tids = _setup_group_stage(4)
    ff = record_forfeit("GM_FF", "T4", team_a="T1", team_b="T4", stage="group")
    assert ff["match"]["status"] == "forfeited"
    assert ff["match"]["winner_id"] == "T1"
    assert ff["match"]["forfeit_loser"] == "T4"
    assert get_team_standing("T1")["points"] == 3
    assert get_team_standing("T4")["losses"] == 1

    generate_bracket(tids)
    wo = record_walkover("UB-R1-M1", "T1")
    assert wo["match"]["status"] == "walkover"
    assert wo["match"]["winner_id"] == "T1"
    assert get_bracket_match("UB-R1-M1")["is_forfeit"] is True
    assert get_bracket_match("UB-R1-M1")["winner_id"] == "T1"


def test_duplicate_and_conflicting_results_are_prevented():
    _setup_group_stage(4)
    create_match("GM1", "T1", "T2", stage="group")

    # Conflicting teams or stage against scheduled match
    with pytest.raises(ValueError, match="Conflicting team_b"):
        record_match_result("GM1", "T1", "T3", 2, 0)
    with pytest.raises(ValueError, match="Conflicting stage"):
        record_match_result("GM1", "T1", "T2", 2, 0, stage="standalone")

    record_match_result("GM1", score_a=2, score_b=0)

    # Duplicate recording on same match_id rejected (standings not double counted)
    with pytest.raises(ValueError, match="Duplicate or conflicting"):
        record_match_result("GM1", score_a=2, score_b=0)
    assert get_team_standing("T1")["matches_played"] == 1

    # Result recorded directly in standings cannot be recorded again via matches
    record_group_match_result("GM_DIRECT", "T3", "T4", 2, 0)
    with pytest.raises(ValueError, match="already recorded in standings"):
        record_match_result("GM_DIRECT", "T3", "T4", 2, 0, stage="group")
    assert get_team_standing("T3")["matches_played"] == 1


def test_invalid_scores_teams_and_cancelled_match():
    _setup_group_stage(4)

    with pytest.raises(ValueError, match="non-negative integer"):
        record_match_result("M_NEG", "T1", "T2", -1, 2)
    with pytest.raises(ValueError, match="non-negative integer"):
        record_match_result("M_BOOL", "T1", "T2", True, 2)
    with pytest.raises(KeyError):
        record_match_result("M_MISS", "T1", "NOPE", 2, 0)
    with pytest.raises(ValueError, match="itself"):
        record_match_result("M_SELF", "T1", "T1", 2, 0)

    create_match("M_CANC", "T1", "T2", stage="standalone")
    cancelled = update_match_status("M_CANC", "cancelled", notes="Rainout")
    assert cancelled["status"] == "cancelled"
    with pytest.raises(ValueError, match="cancelled"):
        record_match_result("M_CANC", score_a=1, score_b=0)


def test_eligibility_and_cheating_disqualification_rules():
    _setup_group_stage(4, with_players=True)
    # Add ineligible team with only 1 player
    register_team("T5", "Short Roster", "Esports", "Delhi")
    register_player("T5_P0", "Solo", "T5", 20, role="main")

    with pytest.raises(ValueError, match="must forfeit"):
        record_match_result(
            "S1", "T1", "T5", 2, 0, stage="standalone", require_eligible=True
        )

    # Ineligible team cannot win via forfeit/walkover
    with pytest.raises(ValueError, match="Ineligible team"):
        record_walkover("S2", "T5", team_a="T1", team_b="T5", stage="standalone", require_eligible=True)

    # Eligible team wins walkover over ineligible team
    ok_wo = record_walkover("S3", "T1", team_a="T1", team_b="T5", stage="standalone", require_eligible=True)
    assert ok_wo["match"]["winner_id"] == "T1"

    # Cheating disqualification: disqualified team cannot win normal match or walkover
    apply_cheating_disqualification("T2")
    with pytest.raises(ValueError, match="Disqualified team"):
        record_match_result("GM_DQ1", "T2", "T1", 2, 0, stage="group")

    with pytest.raises(ValueError, match="Disqualified team"):
        record_walkover("GM_DQ2", "T2", team_a="T1", team_b="T2", stage="group")

    # Opponent wins cleanly when disqualified team forfeits
    ff_dq = record_forfeit("GM_DQ3", "T2", team_a="T1", team_b="T2", stage="group")
    assert ff_dq["match"]["winner_id"] == "T1"


def test_future_match_created_after_roster_ineligibility_is_auto_forfeited():
    register_team("T1", "Team One")
    register_team("SHORT", "Short Roster")
    for player_number in range(4):
        register_player(
            f"SHORT_P{player_number}",
            f"Player {player_number}",
            "SHORT",
            20,
        )
    lock_roster("SHORT")

    match = create_match(
        "FUTURE_SHORT", "T1", "SHORT", stage="standalone"
    )

    assert match["status"] == "forfeited"
    assert match["forfeit_loser"] == "SHORT"
    assert match["winner_id"] == "T1"


def test_atomic_rollback_and_cli_integration(monkeypatch, capsys):
    _setup_group_stage(4)

    # Atomic failure on matches.csv must roll back standings update too
    with monkeypatch.context() as mp:
        mp.setattr(
            "modules.matches.os.replace",
            lambda src, dst: (_ for _ in ()).throw(OSError("disk error")),
        )
        with pytest.raises(OSError, match="disk error"):
            record_match_result("GM_FAIL", "T1", "T2", 2, 0, stage="group")
    assert get_team_standing("T1")["matches_played"] == 0
    assert list_matches() == []

    # CLI commands
    monkeypatch.setattr(
        sys, "argv", ["main.py", "create-match", "GM1", "T1", "T2", "--stage", "group"]
    )
    cli_main.main()
    assert "'status': 'scheduled'" in capsys.readouterr().out

    monkeypatch.setattr(sys, "argv", ["main.py", "record-match", "GM1", "2", "0"])
    cli_main.main()
    assert "'winner_id': 'T1'" in capsys.readouterr().out

    monkeypatch.setattr(
        sys,
        "argv",
        ["main.py", "forfeit-match", "GM2", "T4", "--team-a", "T3", "--team-b", "T4", "--stage", "group"],
    )
    cli_main.main()
    assert "'status': 'forfeited'" in capsys.readouterr().out

    monkeypatch.setattr(sys, "argv", ["main.py", "show-match", "GM1"])
    cli_main.main()
    assert "'match_id': 'GM1'" in capsys.readouterr().out

    monkeypatch.setattr(sys, "argv", ["main.py", "list-matches", "--stage", "group"])
    cli_main.main()
    out_list = capsys.readouterr().out
    assert "GM1" in out_list and "GM2" in out_list

    assert get_match("GM1")["score_a"] == 2
    assert len(get_group_standings("A")) == 4

    clear_matches()
    assert list_matches() == []
