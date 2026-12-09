import pytest

from modules.penalties import (
    reset_penalties,
    apply_toxic_behaviour,
    apply_late_roster_penalty,
    apply_cheating_disqualification,
    is_cheating_disqualified,
    get_team_penalty,
)


@pytest.fixture(autouse=True)
def clear_penalty_state(tmp_path, monkeypatch):
    monkeypatch.setattr(
        "modules.penalties.TEAM_PENALTIES_CSV",
        tmp_path / "team_penalties.csv",
    )
    reset_penalties()
    yield
    reset_penalties()


def test_toxic_behaviour_warning_then_fine():
    first = apply_toxic_behaviour("T1")
    assert first["action"] == "warning"
    assert first["fine"] == 0

    second = apply_toxic_behaviour("T1")
    assert second["action"] == "fine"
    assert second["fine"] == 10000
    assert get_team_penalty("T1") == 10000


def test_late_roster_submission_is_5_percent():
    result = apply_late_roster_penalty("T2", "200000")
    assert result["deduction"] == 10000
    assert result["net_prize"] == 190000


def test_cheating_disqualification_forfeits_and_voids_results():
    result = apply_cheating_disqualification("T3")
    assert result["disqualified"] is True
    assert result["prize_forfeited"] is True
    assert result["results_voided"] is True
    assert result["opponents"] == "wins credited"
    assert is_cheating_disqualified("T3") is True


def test_prize_share_can_be_exactly_10000_after_fine():
    from modules.penalties import apply_team_fine
    apply_team_fine("T4", "10000", "Repeated toxic behaviour")
    net_share = 20000 - get_team_penalty("T4")

    from modules.prize_distribution import calculate_tds
    result = calculate_tds(net_share)
    assert net_share == 10000
    assert result["tds"] == 0


def test_late_roster_deduction_rounds_to_nearest_rupee():
    result = apply_late_roster_penalty("T5", "10001")
    assert result["deduction"] == 500
    assert result["net_prize"] == 9501
