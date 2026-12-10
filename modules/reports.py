from modules.registration import list_players, list_teams
from modules.penalties import get_team_penalty
from datetime import datetime, timedelta
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

from modules.prize_distribution import calculate_tds
import csv
from pathlib import Path
from config import PLAYER_PAYOUTS_CSV, TEAM_PAYOUT_SUMMARIES_CSV

PLAYER_PAYOUT_FIELDS = [
    "team_id", "player_id", "gross_winnings", "fines", "tds",
    "net_payout", "scheduled_date", "held", "payout_status",
]


def _write_csv(path: Path, fields: list[str], row: dict) -> None:
    """Upsert one payout record by its configured natural key."""
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        with path.open("r", newline="", encoding="utf-8") as handle:
            existing = list(csv.DictReader(handle))
    else:
        existing = []

    keys = ("team_id", "player_id") if "player_id" in row else ("team_id",)
    row_key = tuple(str(row[key]) for key in keys)
    output = [
        old for old in existing
        if tuple(str(old.get(key, "")) for key in keys) != row_key
    ]
    output.append(row)

    temp = path.with_suffix(path.suffix + ".tmp")
    with temp.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerows(output)
        handle.flush()
    temp.replace(path)


def persist_player_payout(team_id: str, player_id: str,
                          gross_winnings: Decimal, fines: Decimal,
                          tds: Decimal, net_payout: Decimal,
                          scheduled_date: datetime | None,
                          held: bool) -> dict:
    """Persist one player's payout statement."""
    row = {
        "team_id": str(team_id),
        "player_id": str(player_id),
        "gross_winnings": str(gross_winnings),
        "fines": str(fines),
        "tds": str(tds),
        "net_payout": str(net_payout),
        "scheduled_date": "" if scheduled_date is None else scheduled_date.isoformat(),
        "held": str(held).lower(),
        "payout_status": "held" if held else "scheduled",
    }
    _write_csv(
        PLAYER_PAYOUTS_CSV,
        PLAYER_PAYOUT_FIELDS,
        row,
    )
    return row


def void_team_player_payouts(team_id: str) -> list[dict]:
    """Replace outstanding player awards with zero-value forfeiture statements."""
    path = Path(PLAYER_PAYOUTS_CSV)
    if not path.exists():
        return []
    with path.open("r", newline="", encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle))

    voided = []
    for row in rows:
        if row.get("team_id") != str(team_id):
            continue
        row.update({
            "gross_winnings": "0",
            "fines": row.get("fines", "0") or "0",
            "tds": "0",
            "net_payout": "0",
            "scheduled_date": "",
            "held": "false",
            "payout_status": "forfeited",
        })
        voided.append(row)

    if voided:
        path.parent.mkdir(parents=True, exist_ok=True)
        temp = path.with_suffix(path.suffix + ".tmp")
        with temp.open("w", newline="", encoding="utf-8") as handle:
            writer = csv.DictWriter(handle, fieldnames=PLAYER_PAYOUT_FIELDS)
            writer.writeheader()
            writer.writerows(rows)
        temp.replace(path)
    return voided


def persist_team_payout_summary(team_id: str, summary: dict) -> dict:
    """Persist a team-level payout summary."""
    row = {
        "team_id": str(team_id),
        "gross_winnings": str(summary["gross_winnings"]),
        "taxable_base": str(summary["taxable_base"]),
        "fines": str(summary["fines"]),
        "net_distributable": str(summary["net_distributable"]),
        "organisation_amount": str(summary["organisation_amount"]),
        "disqualified": str(summary["disqualified"]).lower(),
        "scheduled_date": (
            "" if summary["scheduled_date"] is None
            else summary["scheduled_date"].isoformat()
        ),
        "held": str(summary["held"]).lower(),
    }
    _write_csv(
        TEAM_PAYOUT_SUMMARIES_CSV,
        ["team_id", "gross_winnings", "taxable_base", "fines",
         "net_distributable", "organisation_amount", "disqualified",
         "scheduled_date", "held"],
        row,
    )
    return row


def team_report(team_id: str) -> dict:
    team_id = str(team_id)
    team = next((row for row in list_teams() if row["team_id"] == team_id), None)
    if team is None:
        return {"error": "Team not found"}
    players = list_players(team_id)
    return {
        "team": team,
        "players": players,
        "player_count": len(players),
        "penalty_points": get_team_penalty(team_id),
    }


def tournament_summary() -> dict:
    teams = list_teams()
    players = list_players()
    return {
        "team_count": len(teams),
        "player_count": len(players),
        "teams": teams,
    }


def mvp_bonus(player_ratings: dict[str, list[Decimal] | list[float] | list[int]],
              bonus: Decimal | int | float | str = Decimal("100000")) -> dict:
    """Award the ₹1,00,000 MVP bonus, equally splitting tied averages."""
    try:
        bonus = bonus if isinstance(bonus, Decimal) else Decimal(str(bonus))
    except (InvalidOperation, TypeError, ValueError) as exc:
        raise ValueError("MVP bonus must be a finite non-negative amount") from exc
    if not bonus.is_finite() or bonus < 0:
        raise ValueError("MVP bonus must be a finite non-negative amount")
    bonus = bonus.quantize(Decimal("1"), rounding=ROUND_HALF_UP)
    if not player_ratings:
        return {"winners": [], "bonus": bonus, "payout_per_player": Decimal("0"),
                "tds": {}}

    averages = {}
    for raw_player_id, ratings in player_ratings.items():
        player_id = str(raw_player_id).strip()
        if not player_id:
            raise ValueError("MVP player IDs cannot be blank")
        if not isinstance(ratings, (list, tuple)):
            raise ValueError("Each MVP player must have a sequence of ratings")
        if not ratings:
            continue
        normalized_ratings = []
        for rating in ratings:
            try:
                score = rating if isinstance(rating, Decimal) else Decimal(str(rating))
            except (InvalidOperation, TypeError, ValueError) as exc:
                raise ValueError(
                    f"MVP rating for {player_id} must be a finite number"
                ) from exc
            if not score.is_finite():
                raise ValueError(
                    f"MVP rating for {player_id} must be a finite number"
                )
            normalized_ratings.append(score)
        if normalized_ratings:
            averages[player_id] = sum(
                normalized_ratings, Decimal("0")
            ) / Decimal(len(normalized_ratings))

    if not averages:
        return {
            "winners": [],
            "bonus": bonus,
            "payout_per_player": Decimal("0"),
            "tds": {},
        }

    highest = max(averages.values())
    winners = sorted(player_id for player_id, average in averages.items()
                     if average == highest)
    amount = bonus / Decimal(len(winners))
    amount = amount.quantize(Decimal("1"), rounding=ROUND_HALF_UP)
    payout = {player_id: calculate_tds(amount) for player_id in winners}
    return {
        "winners": winners,
        "bonus": bonus,
        "payout_per_player": amount,
        "tds": payout,
    }


def build_payout_report(winner_name: str, gross_share: int | float | str | Decimal,
                        final_date: datetime, dispute_open: bool = False,
                        anti_cheat_review_open: bool = False) -> dict:
    """Build a payout report and hold payment for open disputes or reviews."""
    share = (
        gross_share if isinstance(gross_share, Decimal)
        else Decimal(str(gross_share))
    )
    share = share.quantize(Decimal("1"), rounding=ROUND_HALF_UP)
    tax = calculate_tds(share)
    hold = dispute_open or anti_cheat_review_open
    return {
        "winner": winner_name,
        "gross_share": share,
        "tds": tax["tds"],
        "net_payout": tax["payout"],
        "scheduled_date": None if hold else final_date + timedelta(days=30),
        "held": hold,
        "reason": ("Dispute or anti-cheat review is open" if hold else ""),
    }
