import argparse
from datetime import datetime
from decimal import Decimal

from modules.registration import register_team, register_player, list_teams
from modules.eligibility import check_team_eligibility, lock_roster
from modules.penalties import (
    apply_team_penalty,
    apply_team_fine,
    apply_toxic_behaviour,
    apply_cheating_disqualification,
)
from modules.prize_distribution import (
    distribute_prize_pool,
    calculate_tds,
    distribute_org_and_players,
    orchestrate_team_payout,
)
from modules.reports import tournament_summary, team_report, build_payout_report


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Sports Tournament Management System")
    sub = parser.add_subparsers(dest="command", required=True)

    team = sub.add_parser("register-team")
    team.add_argument("team_id")
    team.add_argument("team_name")
    team.add_argument("--sport", default="")
    team.add_argument("--city", default="")

    player = sub.add_parser("register-player")
    player.add_argument("player_id")
    player.add_argument("player_name")
    player.add_argument("team_id")
    player.add_argument("age", type=int)
    player.add_argument("--role", choices=["main", "substitute"], default="main")

    eligibility = sub.add_parser("check-team")
    eligibility.add_argument("team_id")
    eligibility.add_argument("--lan", action="store_true", help="Apply final-LAN age rule")

    lock = sub.add_parser("lock-roster")
    lock.add_argument("team_id")

    penalty = sub.add_parser("penalty")
    penalty.add_argument("team_id")
    penalty.add_argument("points", nargs="?", type=int, default=0)
    penalty.add_argument("--reason", default="")
    penalty.add_argument("--fine", type=Decimal, default=None,
                         help="Monetary fine in rupees")

    prizes = sub.add_parser("prizes")
    prizes.add_argument("pool", type=Decimal)

    tds = sub.add_parser("tds")
    tds.add_argument("share", type=Decimal)

    toxic = sub.add_parser("toxic")
    toxic.add_argument("team_id")

    disqualify = sub.add_parser("disqualify-cheating")
    disqualify.add_argument("team_id")

    split = sub.add_parser("split-prize")
    split.add_argument("team_prize", type=Decimal)
    split.add_argument("organisation_percent", type=Decimal)

    payout = sub.add_parser("payout")
    payout.add_argument("team_id")
    payout.add_argument("gross_team_prize", type=Decimal)
    payout.add_argument("organisation_percent", type=Decimal)
    payout.add_argument("--final-date", required=True,
                        help="Final date in YYYY-MM-DD format")
    payout.add_argument("--player-maps", default="",
                        help="Comma-separated player_id=maps entries")
    payout.add_argument("--substitute-ids", default="",
                        help="Comma-separated substitute player IDs")
    payout.add_argument("--late-roster", action="store_true")
    payout.add_argument("--dispute", action="store_true")
    payout.add_argument("--anti-cheat-review", action="store_true")

    sub.add_parser("summary")
    report = sub.add_parser("team-report")
    report.add_argument("team_id")
    sub.add_parser("list-teams")
    return parser


def main() -> None:
    args = build_parser().parse_args()
    if args.command == "register-team":
        print(register_team(args.team_id, args.team_name, args.sport, args.city))
    elif args.command == "register-player":
        print(register_player(args.player_id, args.player_name, args.team_id,
                              args.age, role=args.role))
    elif args.command == "check-team":
        print(check_team_eligibility(args.team_id, final_lan=args.lan))
    elif args.command == "lock-roster":
        print(lock_roster(args.team_id))
    elif args.command == "penalty":
        if args.fine is not None:
            print(apply_team_fine(args.team_id, args.fine, args.reason))
        else:
            print(apply_team_penalty(args.team_id, args.points, args.reason))
    elif args.command == "prizes":
        print(distribute_prize_pool(args.pool))
    elif args.command == "tds":
        print(calculate_tds(args.share))
    elif args.command == "toxic":
        print(apply_toxic_behaviour(args.team_id))
    elif args.command == "disqualify-cheating":
        print(apply_cheating_disqualification(args.team_id))
    elif args.command == "split-prize":
        print(distribute_org_and_players(
            args.team_prize, args.organisation_percent, {}
        ))
    elif args.command == "payout":
        player_maps = {}
        if args.player_maps:
            for item in args.player_maps.split(","):
                player_id, maps_played = item.strip().split("=", 1)
                player_maps[player_id.strip()] = int(maps_played.strip())
        substitute_ids = {
            item.strip() for item in args.substitute_ids.split(",")
            if item.strip()
        }
        final_date = datetime.strptime(args.final_date, "%Y-%m-%d")
        print(orchestrate_team_payout(
            args.team_id,
            args.gross_team_prize,
            args.organisation_percent,
            player_maps,
            final_date,
            substitute_ids=substitute_ids,
            late_roster_penalty=args.late_roster,
            dispute_open=args.dispute,
            anti_cheat_review_open=args.anti_cheat_review,
        ))
    elif args.command == "summary":
        print(tournament_summary())
    elif args.command == "team-report":
        print(team_report(args.team_id))
    elif args.command == "list-teams":
        print(list_teams())


if __name__ == "__main__":
    main()
