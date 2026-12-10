from decimal import Decimal, ROUND_HALF_UP
import csv
from pathlib import Path

from config import TEAM_PENALTIES_CSV


_team_penalties: dict[str, Decimal] = {}
_team_fines: dict[str, Decimal] = {}
_player_penalties: dict[str, Decimal] = {}
_toxic_warnings: dict[str, int] = {}
_cheating_disqualifications: set[str] = set()
_late_roster_deductions: dict[str, Decimal] = {}


def _load_persisted_state() -> None:
    """Rebuild penalty state from the CSV audit log for restart safety."""
    path: Path = TEAM_PENALTIES_CSV
    _team_penalties.clear()
    _team_fines.clear()
    _toxic_warnings.clear()
    _cheating_disqualifications.clear()
    _late_roster_deductions.clear()
    if not path.exists():
        return

    with path.open("r", newline="", encoding="utf-8") as handle:
        for row in csv.DictReader(handle):
            team_id = row["team_id"]
            penalty_type = row["penalty_type"]
            amount = _decimal(row["amount"])
            if penalty_type in {"points", "fine", "late_roster"}:
                _team_penalties[team_id] = (
                    _team_penalties.get(team_id, Decimal("0")) + amount
                )
            if penalty_type in {"fine", "late_roster"}:
                _team_fines[team_id] = (
                    _team_fines.get(team_id, Decimal("0")) + amount
                )
            if penalty_type == "late_roster":
                _late_roster_deductions[team_id] = amount
            elif (
                penalty_type == "fine"
                and row.get("reason") == "Late roster submission"
            ):
                _late_roster_deductions[team_id] = amount
            if penalty_type == "warning":
                _toxic_warnings[team_id] = _toxic_warnings.get(team_id, 0) + 1
            elif penalty_type == "fine" and row.get("reason") == "Repeated toxic behaviour":
                _toxic_warnings[team_id] = _toxic_warnings.get(team_id, 1) + 1
            if penalty_type == "disqualification":
                _cheating_disqualifications.add(team_id)


def apply_team_penalty(team_id: str, points: int, reason: str = "") -> dict:
    _load_persisted_state()
    team_id = str(team_id)
    points_decimal = _decimal(points)
    if points_decimal < 0:
        raise ValueError("Penalty points must not be negative")
    _team_penalties[team_id] = _team_penalties.get(team_id, Decimal("0")) + points_decimal
    record = {
        "team_id": team_id,
        "points": points,
        "reason": reason,
        "total": _team_penalties[team_id],
    }
    persist_team_penalty(team_id, "points", points_decimal, reason)
    return record


def apply_player_penalty(player_id: str, points: int, reason: str = "") -> dict:
    player_id = str(player_id)
    points_decimal = _decimal(points)
    if points_decimal < 0:
        raise ValueError("Penalty points must not be negative")
    _player_penalties[player_id] = _player_penalties.get(
        player_id, Decimal("0")
    ) + points_decimal
    return {"player_id": player_id, "points": points, "reason": reason,
            "total": _player_penalties[player_id]}


def _decimal(value: int | float | str | Decimal) -> Decimal:
    if isinstance(value, Decimal):
        return value
    return Decimal(str(value))


def get_team_penalty(team_id: str) -> Decimal:
    _load_persisted_state()
    return _team_penalties.get(str(team_id), Decimal("0"))


def get_team_fine(team_id: str) -> Decimal:
    _load_persisted_state()
    return _team_fines.get(str(team_id), Decimal("0"))


def get_player_penalty(player_id: str) -> Decimal:
    return _player_penalties.get(str(player_id), Decimal("0"))


def apply_toxic_behaviour(team_id: str) -> dict:
    """Apply a warning to the first incident and a ₹10,000 fine to the second."""
    _load_persisted_state()
    team_id = str(team_id)
    warning_count = _toxic_warnings.get(team_id, 0) + 1
    _toxic_warnings[team_id] = warning_count

    if warning_count == 1:
        record = {
            "team_id": team_id,
            "action": "warning",
            "fine": Decimal("0"),
            "warning_count": warning_count,
        }
        persist_team_penalty(team_id, "warning", Decimal("0"), "Toxic behaviour")
        return record

    fine = Decimal("10000")
    apply_team_fine(team_id, fine, "Repeated toxic behaviour")
    return {
        "team_id": team_id,
        "action": "fine",
        "fine": fine,
        "warning_count": warning_count,
    }


def apply_team_fine(team_id: str, amount: int | float | str | Decimal,
                    reason: str = "") -> dict:
    """Deduct a fine from the team's prize during later payout calculations."""
    _load_persisted_state()
    amount_decimal = _decimal(amount)
    if amount_decimal < 0:
        raise ValueError("Fine cannot be negative")
    team_id = str(team_id)
    _team_penalties[team_id] = (
        _team_penalties.get(team_id, Decimal("0")) + amount_decimal
    )
    _team_fines[str(team_id)] = (
        _team_fines.get(str(team_id), Decimal("0")) + amount_decimal
    )
    record = {
        "team_id": team_id,
        "points": amount_decimal,
        "reason": reason,
        "total": _team_penalties[team_id],
        "amount": amount_decimal,
    }
    persist_team_penalty(team_id, "fine", amount_decimal, reason)
    return record


def persist_team_penalty(team_id: str, penalty_type: str,
                         amount: int | float | str | Decimal,
                         reason: str = "") -> dict:
    """Append a team penalty to team_penalties.csv."""
    path: Path = TEAM_PENALTIES_CSV
    path.parent.mkdir(parents=True, exist_ok=True)
    fields = ["team_id", "penalty_type", "amount", "reason", "total"]
    row = {
        "team_id": str(team_id),
        "penalty_type": str(penalty_type),
        "amount": str(amount),
        "reason": str(reason),
        "total": str(
            _team_fines.get(str(team_id), Decimal("0"))
            if penalty_type in {"fine", "late_roster"}
            else _team_penalties.get(str(team_id), Decimal("0"))
        ),
    }
    needs_header = not path.exists()
    with path.open("a", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        if needs_header:
            writer.writeheader()
        writer.writerow(row)
    return row


def apply_late_roster_penalty(team_id: str, prize_amount: int | float | str | Decimal,
                              return_prize: bool = True) -> dict:
    """Deduct 5 percent of the team's prize for a late roster submission."""
    _load_persisted_state()
    team_id = str(team_id)
    prize = _decimal(prize_amount)
    if prize < 0:
        raise ValueError("Prize amount cannot be negative")
    deduction = _late_roster_deductions.get(team_id)
    if deduction is None:
        deduction = (prize * Decimal("0.05")).quantize(
            Decimal("1"), rounding=ROUND_HALF_UP
        )
        _late_roster_deductions[team_id] = deduction
        _team_penalties[team_id] = (
            _team_penalties.get(team_id, Decimal("0")) + deduction
        )
        _team_fines[team_id] = (
            _team_fines.get(team_id, Decimal("0")) + deduction
        )
        persist_team_penalty(
            team_id, "late_roster", deduction, "Late roster submission"
        )
    net_prize = prize - deduction
    return {
        "team_id": str(team_id),
        "deduction": deduction,
        "net_prize": net_prize,
        "prize": prize if return_prize else net_prize,
    }


def apply_cheating_disqualification(team_id: str) -> dict:
    """Void a disqualified team's results and forfeit its prize."""
    _load_persisted_state()
    team_id = str(team_id)
    if team_id in _cheating_disqualifications:
        return {
            "team_id": team_id,
            "disqualified": True,
            "prize_forfeited": True,
            "results_voided": True,
            "opponents": "wins credited",
        }
    _cheating_disqualifications.add(team_id)
    persist_team_penalty(
        team_id, "disqualification", Decimal("0"), "Cheating"
    )

    from modules.bracket import (
        BRACKET_CSV,
        list_bracket_matches,
        record_bracket_match_result,
    )
    if BRACKET_CSV.exists():
        for match in list_bracket_matches(status="ready"):
            if team_id not in {match["team_a"], match["team_b"]}:
                continue
            winner = (
                match["team_b"] if match["team_a"] == team_id
                else match["team_a"]
            )
            scores = (0, 2) if match["team_a"] == team_id else (2, 0)
            record_bracket_match_result(
                match["match_id"],
                *scores,
                is_forfeit=True,
                forfeit_loser=team_id,
            )

    from modules.matches import MATCHES_CSV, list_matches, record_forfeit
    if MATCHES_CSV.exists():
        for match in list_matches(status="scheduled", team_id=team_id):
            record_forfeit(
                match["match_id"],
                team_id,
                stage=match["stage"],
                group_name=match.get("group_name") or None,
                score_winner=2,
                score_loser=0,
                notes="Automatic forfeit after cheating disqualification",
            )

    from modules.standings import _standings_path, recalculate_standings

    if _standings_path().exists():
        recalculate_standings()

    return {
        "team_id": team_id,
        "disqualified": True,
        "prize_forfeited": True,
        "results_voided": True,
        "opponents": "wins credited",
    }


def is_cheating_disqualified(team_id: str) -> bool:
    _load_persisted_state()
    return str(team_id) in _cheating_disqualifications


def reset_penalties() -> None:
    """Clear in-memory penalty state, primarily for test isolation."""
    _team_penalties.clear()
    _team_fines.clear()
    _player_penalties.clear()
    _toxic_warnings.clear()
    _cheating_disqualifications.clear()
    _late_roster_deductions.clear()

