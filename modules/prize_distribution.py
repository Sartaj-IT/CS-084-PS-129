from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from datetime import timedelta


TOTAL_PRIZE_POOL = Decimal("5000000")
PLACE_PERCENTAGES = {
    1: Decimal("40"),
    2: Decimal("20"),
    3: Decimal("12"),
    4: Decimal("8"),
    5: Decimal("4"),
    6: Decimal("4"),
    7: Decimal("3"),
    8: Decimal("3"),
}
TDS_RATE = Decimal("0.30")
TDS_THRESHOLD = Decimal("10000")
UNALLOCATED_PLACE_PERCENTAGE = Decimal("100") - sum(
    PLACE_PERCENTAGES.values(), Decimal("0")
)


def _money(value: int | float | str | Decimal) -> Decimal:
    if not isinstance(value, Decimal):
        value = Decimal(str(value))
    if not value.is_finite():
        raise ValueError("Financial value must be finite")
    if value < 0:
        raise ValueError("Financial value cannot be negative")
    return value.quantize(Decimal("1"), rounding=ROUND_HALF_UP)


def distribute_prize_pool(total_prize: int | float | str | Decimal = TOTAL_PRIZE_POOL,
                          percentages: list[float] | None = None) -> list[dict]:
    """Distribute the tournament prize pool using BR-09 percentages."""
    if percentages is not None:
        if not percentages:
            return []
        if any(Decimal(str(value)) < 0 for value in percentages):
            raise ValueError("Prize percentages cannot be negative")
        if sum(Decimal(str(value)) for value in percentages) != Decimal("100"):
            raise ValueError("Prize percentages must sum to 100")
        records = []
        pool = _money(total_prize)
        allocated = Decimal("0")
        for place, percentage in enumerate(percentages, start=1):
            if place == len(percentages):
                amount = pool - allocated
            else:
                amount = (pool * Decimal(str(percentage)) / Decimal("100")).quantize(
                    Decimal("1"), rounding=ROUND_HALF_UP
                )
                allocated += amount
            records.append({"place": place, "percentage": percentage,
                            "amount": amount})
        return records

    pool = _money(total_prize)
    records = []
    for place in range(1, 9):
        amount = (pool * PLACE_PERCENTAGES[place] / Decimal("100")).quantize(
            Decimal("1"), rounding=ROUND_HALF_UP
        )
        records.append({"place": place, "percentage": PLACE_PERCENTAGES[place],
                        "amount": amount})
    return records


def summarize_prize_pool(
    total_prize: int | float | str | Decimal = TOTAL_PRIZE_POOL,
) -> dict:
    """Return placement awards and explicitly show the unallocated pool balance."""
    pool = _money(total_prize)
    placements = distribute_prize_pool(pool)
    allocated = sum(
        (record["amount"] for record in placements), Decimal("0")
    )
    return {
        "total_pool": pool,
        "allocated": allocated,
        "unallocated_percentage": UNALLOCATED_PLACE_PERCENTAGE,
        "unallocated_amount": pool - allocated,
        "placements": placements,
    }


def place_prize(place: int,
                total_prize: int | float | str | Decimal = TOTAL_PRIZE_POOL) -> Decimal:
    """Return the prize for a finishing place, or zero outside places 1-8."""
    if not isinstance(place, int):
        raise ValueError("Place must be an integer")
    if place not in PLACE_PERCENTAGES:
        return Decimal("0")
    amount = _money(total_prize) * PLACE_PERCENTAGES[place] / Decimal("100")
    return amount.quantize(Decimal("1"), rounding=ROUND_HALF_UP)


def calculate_team_net_prize(team_id: str,
                             gross_team_prize: int | float | str | Decimal) -> dict:
    """Apply cheating forfeiture and all recorded fines before player splitting."""
    from modules.penalties import (
        get_team_fine,
        is_cheating_disqualified,
    )

    gross = _money(gross_team_prize)
    if is_cheating_disqualified(team_id):
        return {
            "gross_prize": gross,
            "fines": get_team_fine(team_id),
            "net_prize": Decimal("0"),
            "cheating_disqualified": True,
        }

    fines = get_team_fine(team_id)
    net = max(gross - fines, Decimal("0"))
    return {
        "gross_prize": gross,
        "fines": fines,
        "net_prize": net,
        "cheating_disqualified": False,
    }


def calculate_tds(winner_share: int | float | str | Decimal) -> dict:
    """Calculate 30 percent TDS when a winner's share is above ₹10,000."""
    share = _money(winner_share)
    tds = _money(share * TDS_RATE) if share > TDS_THRESHOLD else Decimal("0")
    payout = share - tds
    return {"share": share, "tds": tds, "payout": payout}


def distribute_org_and_players(team_prize: int | float | str | Decimal,
                               organisation_share: int | float | str | Decimal,
                               player_maps: dict[str, int],
                               substitute_ids: set[str] | None = None,
                               team_map_total: int | None = None) -> dict:
    """Split net team prize between organisation and player pool."""
    prize = _money(team_prize)
    try:
        organisation_percent = Decimal(str(organisation_share))
    except (InvalidOperation, TypeError, ValueError) as exc:
        raise ValueError("Organisation share must be a finite percentage") from exc
    if not organisation_percent.is_finite():
        raise ValueError("Organisation share must be a finite percentage")
    if organisation_percent < 0 or organisation_percent > Decimal("20"):
        raise ValueError("Organisation contracted share cannot exceed 20 percent")
    if not isinstance(player_maps, dict):
        raise ValueError("Player map counts must be a player-to-count dictionary")
    for player_id, maps_played in player_maps.items():
        if not str(player_id).strip():
            raise ValueError("Player IDs in map counts cannot be blank")
        if (
            isinstance(maps_played, bool)
            or not isinstance(maps_played, int)
            or maps_played < 0
        ):
            raise ValueError("Player map counts must be non-negative integers")
    if team_map_total is not None and (
        isinstance(team_map_total, bool)
        or not isinstance(team_map_total, int)
        or team_map_total <= 0
    ):
        raise ValueError("Team map total must be a positive integer")

    org_amount = (prize * organisation_percent / Decimal("100")).quantize(
        Decimal("1"), rounding=ROUND_HALF_UP
    )
    player_pool = prize - org_amount
    substitute_ids = substitute_ids or set()

    if not player_maps:
        return {
            "organisation_share_percent": organisation_percent,
            "organisation_amount": org_amount,
            "player_pool": player_pool,
            "player_payouts": {},
        }

    ranked = sorted(player_maps.items(), key=lambda item: (-item[1], item[0]))
    top_players = ranked[:5]
    map_total = team_map_total if team_map_total is not None else sum(player_maps.values())

    weights: dict[str, Decimal] = {}
    for player_id, maps_played in top_players:
        if player_id in substitute_ids:
            substitute_percent = (
                Decimal(maps_played) / Decimal(map_total) * Decimal("100")
                if map_total > 0 else Decimal("0")
            )
            weights[player_id] = (
                Decimal("0.5") if substitute_percent >= Decimal("30") else Decimal("1")
            )
        else:
            weights[player_id] = Decimal("1")

    total_weight = sum(weights.values(), Decimal("0"))
    player_payouts = {}
    allocated = Decimal("0")
    for index, (player_id, _) in enumerate(top_players):
        if index == len(top_players) - 1:
            amount = player_pool - allocated
        else:
            amount = (player_pool * weights[player_id] / total_weight).quantize(
                Decimal("1"), rounding=ROUND_HALF_UP
            )
            allocated += amount
        player_payouts[player_id] = {
            "share_weight": weights[player_id],
            "amount": amount,
            "tds": calculate_tds(amount),
        }

    return {
        "organisation_share_percent": organisation_percent,
        "organisation_amount": org_amount,
        "player_pool": player_pool,
        "player_payouts": player_payouts,
    }


def orchestrate_team_payout(
    team_id: str,
    gross_team_prize: int | float | str | Decimal,
    organisation_share: int | float | str | Decimal,
    player_maps: dict[str, int],
    final_date,
    substitute_ids: set[str] | None = None,
    team_map_total: int | None = None,
    late_roster_penalty: bool = False,
    dispute_open: bool = False,
    anti_cheat_review_open: bool = False,
    enforce_workflow: bool = True,
) -> dict:
    """Create a complete team payout statement in beginner-friendly stages."""
    from modules.penalties import (
        apply_late_roster_penalty,
        is_cheating_disqualified,
        get_team_fine,
    )
    from modules.reports import (
        build_payout_report,
        persist_player_payout,
        persist_team_payout_summary,
        void_team_player_payouts,
    )

    if enforce_workflow:
        from modules.workflow import require_stage

        require_stage(
            "placement",
            team_id=(
                team_id
                if not is_cheating_disqualified(team_id)
                else None
            ),
        )
        from modules.disputes import list_disputes

        dispute_open = dispute_open or any(
            row["status"] in {"open", "under_review"}
            or row.get("replay_status") == "pending"
            for row in list_disputes()
        )

    gross = _money(gross_team_prize)

    disqualified = is_cheating_disqualified(team_id)
    if late_roster_penalty and not disqualified:
        apply_late_roster_penalty(team_id, gross)

    fines = get_team_fine(team_id)
    taxable_base = gross
    if disqualified:
        void_team_player_payouts(team_id)
        net_distributable = Decimal("0")
        organisation_amount = Decimal("0")
        player_splits = {}
    else:
        net_distributable = max(gross - fines, Decimal("0"))
        player_splits = distribute_org_and_players(
            net_distributable,
            organisation_share,
            player_maps,
            substitute_ids=substitute_ids,
            team_map_total=team_map_total,
        )
        organisation_amount = player_splits["organisation_amount"]

    gross_taxable_splits = distribute_org_and_players(
        gross,
        organisation_share,
        player_maps,
        substitute_ids=substitute_ids,
        team_map_total=team_map_total,
    ) if not disqualified else {}

    player_statements = {}
    hold = dispute_open or anti_cheat_review_open
    for player_id, net_split in (
        player_splits.get("player_payouts", {}).items()
    ):
        gross_split = (
            gross_taxable_splits.get("player_payouts", {})
            .get(player_id, {"amount": Decimal("0")})["amount"]
        )
        gross_taxable_share = gross_split
        tds_result = calculate_tds(gross_taxable_share)
        final_net = max(net_split["amount"] - tds_result["tds"], Decimal("0"))

        report = build_payout_report(
            player_id,
            gross_taxable_share,
            final_date,
            dispute_open=dispute_open,
            anti_cheat_review_open=anti_cheat_review_open,
        )
        player_statements[player_id] = {
            "gross_taxable_winnings": gross_taxable_share,
            "share_weight": net_split["share_weight"],
            "fine_deduction_share": max(
                gross_taxable_share - net_split["amount"], Decimal("0")
            ),
            "tds": tds_result["tds"],
            "net_payout": final_net,
            "scheduled_date": report["scheduled_date"],
            "held": report["held"],
        }
        persist_player_payout(
            team_id,
            player_id,
            gross_taxable_share,
            player_statements[player_id]["fine_deduction_share"],
            tds_result["tds"],
            final_net,
            report["scheduled_date"],
            report["held"],
        )

    scheduled_date = (
        None if hold else final_date + timedelta(days=30)
    )
    summary = {
        "gross_winnings": gross,
        "taxable_base": taxable_base,
        "fines": fines,
        "net_distributable": net_distributable,
        "organisation_amount": organisation_amount,
        "disqualified": disqualified,
        "scheduled_date": scheduled_date,
        "held": hold,
    }
    persist_team_payout_summary(team_id, summary)

    summary["players"] = player_statements
    summary["tds_ambiguity"] = (
        "Tax is based on gross winnings and fines are not deducted from the "
        "taxable base. The timing and allocation of TDS across team and "
        "player-level settlements are not specified in BR-11."
    )
    return summary
