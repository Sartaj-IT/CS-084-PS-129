from decimal import Decimal, ROUND_HALF_UP
import csv
from pathlib import Path

from config import TEAM_PENALTIES_CSV


_team_penalties: dict[str, Decimal] = {}
_team_fines: dict[str, Decimal] = {}
_player_penalties: dict[str, Decimal] = {}
_toxic_warnings: dict[str, int] = {}
_cheating_disqualifications: set[str] = set()


def apply_team_penalty(team_id: str, points: int, reason: str = "") -> dict:
    team_id = str(team_id)
    points_decimal = _decimal(points)
    if points_decimal < 0:
        raise ValueError("Penalty points must not be negative")
    _team_penalties[team_id] = _team_penalties.get(team_id, Decimal("0")) + points_decimal
    return {"team_id": team_id, "points": points, "reason": reason,
            "total": _team_penalties[team_id]}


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
    return _team_penalties.get(str(team_id), Decimal("0"))


def get_team_fine(team_id: str) -> Decimal:
    return _team_fines.get(str(team_id), Decimal("0"))


def get_player_penalty(player_id: str) -> Decimal:
    return _player_penalties.get(str(player_id), Decimal("0"))


def apply_toxic_behaviour(team_id: str) -> dict:
    """Apply a warning to the first incident and a ₹10,000 fine to the second."""
    team_id = str(team_id)
    warning_count = _toxic_warnings.get(team_id, 0) + 1
    _toxic_warnings[team_id] = warning_count

    if warning_count == 1:
        return {
            "team_id": team_id,
            "action": "warning",
            "fine": Decimal("0"),
            "warning_count": warning_count,
        }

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
    amount_decimal = _decimal(amount)
    if amount_decimal < 0:
        raise ValueError("Fine cannot be negative")
    record = apply_team_penalty(team_id, amount_decimal, reason)
    _team_fines[str(team_id)] = (
        _team_fines.get(str(team_id), Decimal("0")) + amount_decimal
    )
    record["amount"] = amount_decimal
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
        "total": str(get_team_fine(team_id) if penalty_type == "fine"
                      else get_team_penalty(team_id)),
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
    prize = _decimal(prize_amount)
    if prize < 0:
        raise ValueError("Prize amount cannot be negative")
    deduction = (prize * Decimal("0.05")).quantize(
        Decimal("1"), rounding=ROUND_HALF_UP
    )
    apply_team_fine(team_id, deduction, "Late roster submission")
    net_prize = prize - deduction
    return {
        "team_id": str(team_id),
        "deduction": deduction,
        "net_prize": net_prize,
        "prize": prize if return_prize else net_prize,
    }


def apply_cheating_disqualification(team_id: str) -> dict:
    """Void a disqualified team's results and forfeit its prize."""
    team_id = str(team_id)
    _cheating_disqualifications.add(team_id)
    return {
        "team_id": team_id,
        "disqualified": True,
        "prize_forfeited": True,
        "results_voided": True,
        "opponents": "wins credited",
    }


def is_cheating_disqualified(team_id: str) -> bool:
    return str(team_id) in _cheating_disqualifications


def reset_penalties() -> None:
    """Clear in-memory penalty state, primarily for test isolation."""
    _team_penalties.clear()
    _team_fines.clear()
    _player_penalties.clear()
    _toxic_warnings.clear()
    _cheating_disqualifications.clear()

