from decimal import Decimal
import pytest

from modules.prize_distribution import (
    distribute_prize_pool,
    place_prize,
    distribute_org_and_players,
    calculate_tds,
    calculate_team_net_prize,
)
from modules.reports import mvp_bonus, build_payout_report


def test_prize_distribution_uses_eight_br_rules():
    prizes = distribute_prize_pool()
    assert prizes[0]["amount"] == Decimal("2000000")
    assert prizes[1]["amount"] == Decimal("1000000")
    assert prizes[7]["amount"] == Decimal("150000")
    assert sum(item["amount"] for item in prizes) == Decimal("4700000")


def test_substitute_exactly_30_percent_maps_receives_half_share():
    result = distribute_org_and_players(
        "100000",
        "20",
        {"M1": 25, "M2": 20, "M3": 15, "M4": 20, "S1": 3},
        substitute_ids={"S1"},
        team_map_total=10,
    )
    assert result["organisation_amount"] == Decimal("20000")
    assert result["player_payouts"]["S1"]["share_weight"] == Decimal("0.5")


def test_mvp_tie_splits_bonus_equally():
    result = mvp_bonus({"P1": [18, 20], "P2": [19, 19]})
    assert result["winners"] == ["P1", "P2"]
    assert result["payout_per_player"] == Decimal("50000")


def test_share_exactly_10000_has_no_tds():
    result = calculate_tds("10000")
    assert result["tds"] == Decimal("0")
    assert result["payout"] == Decimal("10000")


def test_share_above_10000_has_30_percent_tds():
    result = calculate_tds("10001")
    assert result["tds"] == Decimal("3000")
    assert result["payout"] == Decimal("7001")


def test_organisation_share_can_equal_20_percent():
    result = distribute_org_and_players("50000", "20", {})
    assert result["organisation_amount"] == Decimal("10000")


def test_organisation_share_cannot_exceed_20_percent():
    with pytest.raises(ValueError, match="20"):
        distribute_org_and_players("50000", "20.01", {})


def test_team_below_5_players_is_zero_prize():
    assert place_prize(9) == Decimal("0")


def test_payout_report_holds_for_open_dispute():
    from datetime import datetime
    report = build_payout_report("P1", "100000", datetime(2026, 1, 1),
                                 dispute_open=True)
    assert report["held"] is True
    assert report["scheduled_date"] is None


def test_payout_report_holds_for_anti_cheat_review():
    from datetime import datetime
    report = build_payout_report(
        "P1", "100000", datetime(2026, 1, 1),
        anti_cheat_review_open=True,
    )
    assert report["held"] is True
    assert report["scheduled_date"] is None


def test_payout_report_is_scheduled_30_days_after_final():
    from datetime import datetime
    report = build_payout_report(
        "P1", "100000", datetime(2026, 1, 1)
    )
    assert report["held"] is False
    assert report["scheduled_date"] == datetime(2026, 1, 31)


def test_fine_is_deducted_before_prize_split_but_not_added_to_tds():
    from modules.penalties import reset_penalties, apply_team_fine

    reset_penalties()
    apply_team_fine("T1", "10000", "Fine")
    net = calculate_team_net_prize("T1", "50000")
    split = distribute_org_and_players(
        net["net_prize"], "0", {"P1": 1}
    )
    gross_winner_share = split["player_payouts"]["P1"]["amount"]
    tds = calculate_tds(gross_winner_share)

    assert net["net_prize"] == Decimal("40000")
    assert tds["share"] == Decimal("40000")
    assert tds["tds"] == Decimal("12000")


def test_cheating_team_receives_no_net_prize():
    from modules.penalties import (
        reset_penalties,
        apply_cheating_disqualification,
    )

    reset_penalties()
    apply_cheating_disqualification("T1")
    result = calculate_team_net_prize("T1", "200000")
    assert result["cheating_disqualified"] is True
    assert result["net_prize"] == Decimal("0")


def test_generic_points_penalty_does_not_reduce_prize_as_a_rupee_fine():
    from modules.penalties import reset_penalties, apply_team_penalty

    reset_penalties()
    apply_team_penalty("T1", 5, "Generic points")
    result = calculate_team_net_prize("T1", "50000")
    assert result["fines"] == Decimal("0")
    assert result["net_prize"] == Decimal("50000")


@pytest.fixture
def isolated_payout_csv(tmp_path, monkeypatch):
    monkeypatch.setattr(
        "modules.reports.PLAYER_PAYOUTS_CSV",
        tmp_path / "player_payouts.csv",
    )
    monkeypatch.setattr(
        "modules.reports.TEAM_PAYOUT_SUMMARIES_CSV",
        tmp_path / "team_payout_summaries.csv",
    )
    monkeypatch.setattr(
        "modules.penalties.TEAM_PENALTIES_CSV",
        tmp_path / "team_penalties.csv",
    )
    from modules.penalties import reset_penalties
    reset_penalties()
    yield tmp_path
    reset_penalties()


def test_end_to_end_normal_winner_payout(isolated_payout_csv):
    from modules.prize_distribution import orchestrate_team_payout
    from datetime import datetime

    result = orchestrate_team_payout(
        "NORMAL",
        "100000",
        "20",
        {"P1": 10, "P2": 8, "P3": 7, "P4": 6, "P5": 5},
        datetime(2026, 1, 1),
    )
    assert result["gross_winnings"] == Decimal("100000")
    assert result["fines"] == Decimal("0")
    assert result["net_distributable"] == Decimal("100000")
    assert result["organisation_amount"] == Decimal("20000")
    assert len(result["players"]) == 5
    assert (isolated_payout_csv / "player_payouts.csv").exists()
    assert (isolated_payout_csv / "team_payout_summaries.csv").exists()


def test_end_to_end_winner_with_monetary_fine(isolated_payout_csv):
    from modules.penalties import apply_team_fine
    from modules.prize_distribution import orchestrate_team_payout
    from datetime import datetime

    apply_team_fine("FINED", "10000", "Toxic behaviour")
    result = orchestrate_team_payout(
        "FINED",
        "100000",
        "0",
        {"P1": 10},
        datetime(2026, 1, 1),
    )
    assert result["gross_winnings"] == Decimal("100000")
    assert result["taxable_base"] == Decimal("100000")
    assert result["fines"] == Decimal("10000")
    assert result["net_distributable"] == Decimal("90000")
    assert result["players"]["P1"]["gross_taxable_winnings"] == Decimal("100000")
    assert (isolated_payout_csv / "team_penalties.csv").exists()


def test_end_to_end_late_roster_penalty(isolated_payout_csv):
    from modules.prize_distribution import orchestrate_team_payout
    from datetime import datetime

    result = orchestrate_team_payout(
        "LATE",
        "200000",
        "0",
        {"P1": 10},
        datetime(2026, 1, 1),
        late_roster_penalty=True,
    )
    assert result["fines"] == Decimal("10000")
    assert result["net_distributable"] == Decimal("190000")


def test_end_to_end_cheating_disqualification(isolated_payout_csv):
    from modules.penalties import apply_cheating_disqualification
    from modules.prize_distribution import orchestrate_team_payout
    from datetime import datetime

    apply_cheating_disqualification("CHEAT")
    result = orchestrate_team_payout(
        "CHEAT",
        "200000",
        "20",
        {"P1": 10},
        datetime(2026, 1, 1),
        late_roster_penalty=True,
    )
    assert result["disqualified"] is True
    assert result["net_distributable"] == Decimal("0")
    assert result["organisation_amount"] == Decimal("0")
    assert result["players"] == {}


def test_end_to_end_substitute_at_30_percent(isolated_payout_csv):
    from modules.prize_distribution import orchestrate_team_payout
    from datetime import datetime

    result = orchestrate_team_payout(
        "SUB",
        "100000",
        "0",
        {"M1": 70, "S1": 30},
        datetime(2026, 1, 1),
        substitute_ids={"S1"},
        team_map_total=100,
    )
    assert "S1" in result["players"]
    assert result["players"]["S1"]["share_weight"] == Decimal("0.5")


def test_end_to_end_tds_threshold(isolated_payout_csv):
    from modules.prize_distribution import orchestrate_team_payout
    from datetime import datetime

    result = orchestrate_team_payout(
        "TDS",
        "10001",
        "0",
        {"P1": 1},
        datetime(2026, 1, 1),
    )
    assert result["players"]["P1"]["gross_taxable_winnings"] == Decimal("10001")
    assert result["players"]["P1"]["tds"] == Decimal("3000")


def test_end_to_end_dispute_hold(isolated_payout_csv):
    from modules.prize_distribution import orchestrate_team_payout
    from datetime import datetime

    result = orchestrate_team_payout(
        "DISPUTE",
        "100000",
        "0",
        {"P1": 1},
        datetime(2026, 1, 1),
        dispute_open=True,
    )
    assert result["held"] is True
    assert result["scheduled_date"] is None
    assert result["players"]["P1"]["held"] is True


def test_end_to_end_anti_cheat_hold(isolated_payout_csv):
    from modules.prize_distribution import orchestrate_team_payout
    from datetime import datetime

    result = orchestrate_team_payout(
        "REVIEW",
        "100000",
        "0",
        {"P1": 1},
        datetime(2026, 1, 1),
        anti_cheat_review_open=True,
    )
    assert result["held"] is True
    assert result["scheduled_date"] is None
