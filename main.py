
import argparse
from datetime import datetime
from decimal import Decimal, InvalidOperation

from modules.registration import register_team, register_player, list_teams
from modules.eligibility import (
    check_team_eligibility,
    lock_roster,
    request_substitute_swap,
)
from modules.penalties import (
    apply_team_penalty,
    apply_team_fine,
    apply_toxic_behaviour,
    apply_cheating_disqualification,
)
from modules.prize_distribution import (
    calculate_tds,
    distribute_org_and_players,
    orchestrate_team_payout,
    summarize_prize_pool,
)
from modules.reports import (
    build_payout_report,
    mvp_bonus,
    team_report,
    tournament_summary,
)
from modules.seeding import (
    assign_manual_seed,
    seed_by_ranking,
    seed_by_weighted_score,
    list_seeds,
)
from modules.groups import generate_groups, list_groups, get_group
from modules.standings import (
    initialize_standings,
    record_group_match_result,
    get_group_standings,
    list_standings,
    get_qualifiers,
)
from modules.bracket import (
    generate_bracket,
    get_bracket,
    list_bracket_matches,
    advance_bracket_match,
    reset_bracket,
)
from modules.matches import (
    create_match,
    record_match_result,
    record_forfeit,
    record_walkover,
    get_match,
    list_matches,
)

# Module 6: Dispute Management
from modules.disputes import (
    create_dispute,
    get_dispute,
    list_disputes,
    start_dispute_review,
    resolve_dispute,
    reject_dispute,
    reopen_dispute,
    uphold_dispute,
)

# Module 7: Match Scheduling
from modules.scheduling import (
    load_regional_ping_table,
    load_team_regions,
    schedule_match,
    get_schedule,
    list_schedule,
    reschedule_match,
    cancel_schedule,
)
from modules.forfeits import record_lateness, record_technical_pause
from modules.map_results import list_map_results, record_map_result
from modules.workflow import get_workflow_status, require_stage


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Sports Tournament Management System"
    )
    sub = parser.add_subparsers(dest="command", required=True)

    # Team registration
    team = sub.add_parser("register-team")
    team.add_argument("team_id")
    team.add_argument("team_name")
    team.add_argument("--sport", default="")
    team.add_argument("--city", default="")
    team.add_argument("--organisation", default="")

    player = sub.add_parser("register-player")
    player.add_argument("player_id")
    player.add_argument("player_name")
    player.add_argument("team_id")
    player.add_argument("age", type=int)
    player.add_argument("--role", choices=["main", "substitute"], default="main")

    # Eligibility
    eligibility = sub.add_parser("check-team")
    eligibility.add_argument("team_id")
    eligibility.add_argument("--lan", action="store_true")

    lock = sub.add_parser("lock-roster")
    lock.add_argument("team_id")

    swap = sub.add_parser("swap-substitute")
    swap.add_argument("team_id")
    swap.add_argument("outgoing_player_id")
    swap.add_argument("replacement_player_id")
    swap.add_argument("replacement_player_name")
    swap.add_argument("replacement_age", type=int)
    swap.add_argument("--requested-at", required=True)
    swap.add_argument("--scheduled-at", required=True)

    # Penalties
    penalty = sub.add_parser("penalty")
    penalty.add_argument("team_id")
    penalty.add_argument("points", nargs="?", type=int, default=0)
    penalty.add_argument("--reason", default="")
    penalty.add_argument("--fine", type=Decimal, default=None)

    # Prize distribution
    prizes = sub.add_parser("prizes")
    prizes.add_argument("pool", type=Decimal)

    mvp = sub.add_parser("mvp")
    mvp.add_argument(
        "--playoff-ratings",
        required=True,
        help="Semicolon-separated player_id=rating,rating entries",
    )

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
    payout.add_argument("--final-date", required=True)
    payout.add_argument("--player-maps", default="")
    payout.add_argument("--team-map-total", type=int, default=None)
    payout.add_argument("--substitute-ids", default="")
    payout.add_argument("--late-roster", action="store_true")
    payout.add_argument("--dispute", action="store_true")
    payout.add_argument("--anti-cheat-review", action="store_true")

    # Reports
    sub.add_parser("summary")

    report = sub.add_parser("team-report")
    report.add_argument("team_id")

    sub.add_parser("list-teams")
    sub.add_parser("workflow-status")

    # Module 1: Team Seeding
    seed_team = sub.add_parser("seed-team")
    seed_team.add_argument("team_id")
    seed_team.add_argument("seed", type=int)
    seed_team.add_argument("--require-eligible", action="store_true")
    seed_team.add_argument("--lan", action="store_true")
    seed_team.add_argument("--overwrite", action="store_true")

    seed_rank = sub.add_parser("seed-ranking")
    seed_rank.add_argument("rankings")
    seed_rank.add_argument("--lower-is-better", action="store_true")
    seed_rank.add_argument("--require-eligible", action="store_true")
    seed_rank.add_argument("--lan", action="store_true")

    seed_weighted = sub.add_parser("seed-weighted")
    seed_weighted.add_argument(
        "--ratings",
        required=True,
        help="Comma-separated team_id=rating-rank-points entries",
    )
    seed_weighted.add_argument(
        "--qualifier-points",
        required=True,
        help="Comma-separated team_id=qualifier-points entries",
    )
    seed_weighted.add_argument("--require-eligible", action="store_true")
    seed_weighted.add_argument("--lan", action="store_true")

    sub.add_parser("list-seeds")

    # Module 2: Group Stage Generation
    gen_groups = sub.add_parser("generate-groups")
    gen_groups.add_argument("--group-size", type=int, default=4)
    gen_groups.add_argument("--num-groups", type=int, default=None)
    gen_groups.add_argument("--include-byes", action="store_true")
    gen_groups.add_argument("--require-eligible", action="store_true")
    gen_groups.add_argument("--filter-ineligible", action="store_true")
    gen_groups.add_argument("--lan", action="store_true")

    list_grp = sub.add_parser("list-groups")
    list_grp.add_argument("--include-byes", action="store_true")

    get_grp = sub.add_parser("get-group")
    get_grp.add_argument("group_name")
    get_grp.add_argument("--include-byes", action="store_true")

    # Module 3: Group Standings and Tiebreakers
    init_std = sub.add_parser("init-standings")
    init_std.add_argument("--group", default=None)
    init_std.add_argument("--qualify-count", type=int, default=2)

    rec_grp = sub.add_parser("record-group-result")
    rec_grp.add_argument("match_id")
    rec_grp.add_argument("team_a")
    rec_grp.add_argument("team_b")
    rec_grp.add_argument("score_a", type=int)
    rec_grp.add_argument("score_b", type=int)
    rec_grp.add_argument("--group", default=None)
    rec_grp.add_argument("--forfeit", action="store_true")
    rec_grp.add_argument("--forfeit-loser", default=None)
    rec_grp.add_argument("--qualify-count", type=int, default=2)

    std_cmd = sub.add_parser("standings")
    std_cmd.add_argument("--group", default=None)
    std_cmd.add_argument("--qualify-count", type=int, default=2)

    qual_cmd = sub.add_parser("qualifiers")
    qual_cmd.add_argument("--group", default=None)
    qual_cmd.add_argument("--qualify-count", type=int, default=2)

    # Module 4: Double Elimination Bracket
    gen_br = sub.add_parser("generate-bracket")
    gen_br.add_argument("--teams", default=None)
    gen_br.add_argument("--qualify-count", type=int, default=2)
    gen_br.add_argument("--from-seeds", action="store_true")
    gen_br.add_argument("--require-eligible", action="store_true")
    gen_br.add_argument("--lan", action="store_true")

    show_br = sub.add_parser("show-bracket")
    show_br.add_argument("--bracket", default=None)
    show_br.add_argument("--status", default=None)

    adv_br = sub.add_parser("advance-bracket")
    adv_br.add_argument("match_id")
    adv_br.add_argument("winner_id")
    adv_br.add_argument("--score-a", type=int, default=None)
    adv_br.add_argument("--score-b", type=int, default=None)
    adv_br.add_argument("--forfeit", action="store_true")

    sub.add_parser("reset-bracket")

    # Module 5: Match Results and Forfeits
    create_m = sub.add_parser("create-match")
    create_m.add_argument("match_id")
    create_m.add_argument("team_a")
    create_m.add_argument("team_b")
    create_m.add_argument(
        "--stage",
        default="group",
        choices=["group", "bracket", "standalone"],
    )
    create_m.add_argument("--group", default=None)
    create_m.add_argument("--notes", default="")

    rec_m = sub.add_parser("record-match")
    rec_m.add_argument("match_id")
    rec_m.add_argument("score_a", type=int)
    rec_m.add_argument("score_b", type=int)
    rec_m.add_argument("--team-a", default=None)
    rec_m.add_argument("--team-b", default=None)
    rec_m.add_argument(
        "--stage",
        default=None,
        choices=["group", "bracket", "standalone"],
    )
    rec_m.add_argument("--group", default=None)
    rec_m.add_argument("--require-eligible", action="store_true")
    rec_m.add_argument("--lan", action="store_true")
    rec_m.add_argument("--notes", default="")

    ff_m = sub.add_parser("forfeit-match")
    ff_m.add_argument("match_id")
    ff_m.add_argument("team_id")
    ff_m.add_argument("--team-a", default=None)
    ff_m.add_argument("--team-b", default=None)
    ff_m.add_argument(
        "--stage",
        default=None,
        choices=["group", "bracket", "standalone"],
    )
    ff_m.add_argument("--group", default=None)
    ff_m.add_argument("--walkover", action="store_true")
    ff_m.add_argument("--notes", default="")

    late = sub.add_parser("record-lateness")
    late.add_argument("match_id")
    late.add_argument("team_id")
    late.add_argument("minutes_late", type=int)

    pause = sub.add_parser("record-pause")
    pause.add_argument("match_id")
    pause.add_argument("map_number", type=int)
    pause.add_argument("duration_minutes", type=int)
    pause.add_argument("--forfeiting-team", default=None)

    record_map = sub.add_parser("record-map-result")
    record_map.add_argument("match_id")
    record_map.add_argument("map_number", type=int)
    record_map.add_argument("winner_id")
    record_map.add_argument("--forfeiting-team", default=None)
    record_map.add_argument(
        "--source",
        choices=["played", "lateness_forfeit", "pause_forfeit", "replay"],
        default="played",
    )

    show_maps = sub.add_parser("list-map-results")
    show_maps.add_argument("match_id")

    show_m = sub.add_parser("show-match")
    show_m.add_argument("match_id")

    list_m = sub.add_parser("list-matches")
    list_m.add_argument("--stage", default=None)
    list_m.add_argument("--status", default=None)
    list_m.add_argument("--team", default=None)
    list_m.add_argument("--group", default=None)

    # Module 6: Dispute Management
    dispute = sub.add_parser("create-dispute")
    dispute.add_argument("match_id")
    dispute.add_argument("team_id")
    dispute.add_argument("description")
    dispute.add_argument("--evidence", default="")
    dispute.add_argument("--map-number", type=int, default=None)

    list_d = sub.add_parser("list-disputes")
    list_d.add_argument("--status", default=None)
    list_d.add_argument("--match", default=None)
    list_d.add_argument("--team", default=None)

    show_d = sub.add_parser("show-dispute")
    show_d.add_argument("dispute_id")

    review_d = sub.add_parser("review-dispute")
    review_d.add_argument("dispute_id")

    resolve_d = sub.add_parser("resolve-dispute")
    resolve_d.add_argument("dispute_id")
    resolve_d.add_argument("resolution")
    resolve_d.add_argument("resolved_by")

    reject_d = sub.add_parser("reject-dispute")
    reject_d.add_argument("dispute_id")
    reject_d.add_argument("reason")
    reject_d.add_argument("resolved_by")

    uphold_d = sub.add_parser("uphold-dispute")
    uphold_d.add_argument("dispute_id")
    uphold_d.add_argument("resolved_by")

    reopen_d = sub.add_parser("reopen-dispute")
    reopen_d.add_argument("dispute_id")

    # Module 7: Match Scheduling
    sched = sub.add_parser("schedule-match")
    sched.add_argument("match_id")
    sched.add_argument("date")
    sched.add_argument("time")
    sched.add_argument("--venue", default="")
    sched.add_argument("--timezone", default="Asia/Kolkata")
    sched.add_argument("--notes", default="")
    sched.add_argument("--team-regions", default=None)
    sched.add_argument("--ping-table", default=None)

    show_s = sub.add_parser("show-schedule")
    show_s.add_argument("match_id")

    list_s = sub.add_parser("list-schedule")
    list_s.add_argument("--status", default=None)
    list_s.add_argument("--date", default=None)

    resched = sub.add_parser("reschedule-match")
    resched.add_argument("match_id")
    resched.add_argument("date")
    resched.add_argument("time")
    resched.add_argument("--venue", default=None)

    cancel_s = sub.add_parser("cancel-schedule")
    cancel_s.add_argument("match_id")

    return parser


def main() -> None:
    args = build_parser().parse_args()

    if args.command == "register-team":
        print(register_team(
            args.team_id,
            args.team_name,
            args.sport,
            args.city,
            organisation=args.organisation,
        ))

    elif args.command == "register-player":
        print(register_player(
            args.player_id, args.player_name, args.team_id,
            args.age, role=args.role
        ))

    elif args.command == "check-team":
        print(check_team_eligibility(args.team_id, final_lan=args.lan))

    elif args.command == "lock-roster":
        print(lock_roster(args.team_id))

    elif args.command == "swap-substitute":
        print(request_substitute_swap(
            args.team_id,
            datetime.fromisoformat(args.requested_at),
            datetime.fromisoformat(args.scheduled_at),
            outgoing_substitute_id=args.outgoing_player_id,
            replacement_player_id=args.replacement_player_id,
            replacement_player_name=args.replacement_player_name,
            replacement_age=args.replacement_age,
        ))

    elif args.command == "penalty":
        if args.fine is not None:
            print(apply_team_fine(args.team_id, args.fine, args.reason))
        else:
            print(apply_team_penalty(args.team_id, args.points, args.reason))

    elif args.command == "prizes":
        print(summarize_prize_pool(args.pool))

    elif args.command == "mvp":
        player_ratings = {}
        for entry in args.playoff_ratings.split(";"):
            if "=" not in entry:
                raise ValueError(
                    "Playoff ratings must use player_id=rating,rating entries"
                )
            player_id, raw_ratings = entry.split("=", 1)
            player_id = player_id.strip()
            if not player_id or player_id in player_ratings:
                raise ValueError("Playoff ratings contain a blank or duplicate player ID")
            try:
                player_ratings[player_id] = [
                    Decimal(value.strip()) for value in raw_ratings.split(",")
                ]
            except (InvalidOperation, ValueError) as exc:
                raise ValueError("Playoff ratings must be numeric") from exc
        print(mvp_bonus(player_ratings))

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
                if "=" not in item:
                    raise ValueError("Player maps must use player_id=maps entries")
                player_id, maps_played = item.split("=", 1)
                player_id = player_id.strip()
                if not player_id or player_id in player_maps:
                    raise ValueError("Player map list contains a blank or duplicate ID")
                try:
                    player_maps[player_id] = int(maps_played.strip())
                except ValueError as exc:
                    raise ValueError("Player map counts must be whole numbers") from exc

        substitute_ids = {
            item.strip() for item in args.substitute_ids.split(",")
            if item.strip()
        }

        final_date = datetime.strptime(args.final_date, "%Y-%m-%d")

        # Automatically check for unresolved disputes involving this team.
        unresolved_disputes = list_disputes(team_id=args.team_id)

        automatic_dispute_hold = any(
            dispute["status"] in {"open", "under_review"}
            or dispute.get("replay_status") == "pending"
            for dispute in unresolved_disputes
        )

        dispute_hold = args.dispute or automatic_dispute_hold

        print(orchestrate_team_payout(
            args.team_id,
            args.gross_team_prize,
            args.organisation_percent,
            player_maps,
            final_date,
            substitute_ids=substitute_ids,
            team_map_total=args.team_map_total,
            late_roster_penalty=args.late_roster,
            dispute_open=dispute_hold,
            anti_cheat_review_open=args.anti_cheat_review,
        ))

    elif args.command == "summary":
        print(tournament_summary())

    elif args.command == "team-report":
        print(team_report(args.team_id))

    elif args.command == "list-teams":
        print(list_teams())

    elif args.command == "workflow-status":
        print(get_workflow_status())

    # Module 1: Team Seeding
    elif args.command == "seed-team":
        print(assign_manual_seed(
            args.team_id,
            args.seed,
            require_eligible=args.require_eligible,
            final_lan=args.lan,
            overwrite=args.overwrite,
        ))

    elif args.command == "seed-ranking":
        ranking_map = {}
        for item in args.rankings.split(","):
            if "=" not in item:
                raise ValueError("Rankings must be in team_id=score format")
            team_id, score = item.strip().split("=", 1)
            ranking_map[team_id.strip()] = float(score.strip())

        print(seed_by_ranking(
            ranking_map,
            higher_is_better=not args.lower_is_better,
            require_eligible=args.require_eligible,
            final_lan=args.lan,
        ))

    elif args.command == "seed-weighted":
        def parse_points_list(raw_value: str, label: str) -> dict[str, float]:
            point_map = {}
            for entry in raw_value.split(","):
                if "=" not in entry:
                    raise ValueError(
                        f"{label} must use comma-separated team_id=points entries"
                    )
                team_id, points = entry.split("=", 1)
                team_id = team_id.strip()
                if not team_id or team_id in point_map:
                    raise ValueError(f"{label} contains a blank or duplicate team ID")
                try:
                    point_map[team_id] = float(points.strip())
                except ValueError as exc:
                    raise ValueError(f"{label} values must be numeric") from exc
            return point_map

        print(seed_by_weighted_score(
            parse_points_list(args.ratings, "ratings"),
            parse_points_list(args.qualifier_points, "qualifier points"),
            require_eligible=args.require_eligible,
            final_lan=args.lan,
        ))

    elif args.command == "list-seeds":
        print(list_seeds())

    # Module 2: Group Stage
    elif args.command == "generate-groups":
        print(generate_groups(
            group_size=args.group_size,
            num_groups=args.num_groups,
            include_byes=args.include_byes,
            require_eligible=args.require_eligible,
            final_lan=args.lan,
            filter_ineligible=args.filter_ineligible,
        ))

    elif args.command == "list-groups":
        print(list_groups(include_byes=args.include_byes))

    elif args.command == "get-group":
        print(get_group(args.group_name, include_byes=args.include_byes))

    # Module 3: Standings
    elif args.command == "init-standings":
        print(initialize_standings(
            group_name=args.group,
            qualify_count=args.qualify_count,
        ))

    elif args.command == "record-group-result":
        print(record_group_match_result(
            args.match_id,
            args.team_a,
            args.team_b,
            args.score_a,
            args.score_b,
            group_name=args.group,
            is_forfeit=args.forfeit,
            forfeit_loser=args.forfeit_loser,
            qualify_count=args.qualify_count,
        ))

    elif args.command == "standings":
        if args.group is not None:
            print(get_group_standings(
                args.group, qualify_count=args.qualify_count
            ))
        else:
            print(list_standings(qualify_count=args.qualify_count))

    elif args.command == "qualifiers":
        print(get_qualifiers(args.group, qualify_count=args.qualify_count))

    # Module 4: Bracket
    elif args.command == "generate-bracket":
        require_stage("group_results")
        team_ids = (
            [item.strip() for item in args.teams.split(",") if item.strip()]
            if args.teams else None
        )
        print(generate_bracket(
            team_ids=team_ids,
            qualify_count=args.qualify_count,
            use_standings=not args.from_seeds,
            require_eligible=args.require_eligible,
            final_lan=args.lan,
        ))

    elif args.command == "show-bracket":
        if args.bracket is not None or args.status is not None:
            print(list_bracket_matches(
                bracket=args.bracket, status=args.status
            ))
        else:
            print(get_bracket())

    elif args.command == "advance-bracket":
        print(advance_bracket_match(
            args.match_id,
            args.winner_id,
            score_a=args.score_a,
            score_b=args.score_b,
            is_forfeit=args.forfeit,
        ))

    elif args.command == "reset-bracket":
        print(reset_bracket())

    # Module 5: Match Results and Forfeits
    elif args.command == "create-match":
        print(create_match(
            args.match_id,
            args.team_a,
            args.team_b,
            stage=args.stage,
            group_name=args.group,
            notes=args.notes,
        ))

    elif args.command == "record-match":
        print(record_match_result(
            args.match_id,
            args.team_a,
            args.team_b,
            args.score_a,
            args.score_b,
            stage=args.stage,
            group_name=args.group,
            require_eligible=args.require_eligible,
            final_lan=args.lan,
            notes=args.notes,
        ))

    elif args.command == "forfeit-match":
        if args.walkover:
            print(record_walkover(
                args.match_id,
                args.team_id,
                team_a=args.team_a,
                team_b=args.team_b,
                stage=args.stage,
                group_name=args.group,
                notes=args.notes,
            ))
        else:
            print(record_forfeit(
                args.match_id,
                args.team_id,
                team_a=args.team_a,
                team_b=args.team_b,
                stage=args.stage,
                group_name=args.group,
                notes=args.notes,
            ))

    elif args.command == "record-lateness":
        print(record_lateness(args.match_id, args.team_id, args.minutes_late))

    elif args.command == "record-pause":
        print(record_technical_pause(
            args.match_id,
            args.map_number,
            args.duration_minutes,
            forfeiting_team_id=args.forfeiting_team,
        ))

    elif args.command == "record-map-result":
        print(record_map_result(
            args.match_id,
            args.map_number,
            args.winner_id,
            forfeiting_team_id=args.forfeiting_team,
            source=args.source,
        ))

    elif args.command == "list-map-results":
        print(list_map_results(args.match_id))

    elif args.command == "show-match":
        print(get_match(args.match_id))

    elif args.command == "list-matches":
        print(list_matches(
            stage=args.stage,
            status=args.status,
            team_id=args.team,
            group_name=args.group,
        ))

    # Module 6: Disputes
    elif args.command == "create-dispute":
        print(create_dispute(
            args.match_id,
            args.team_id,
            args.description,
            args.evidence,
            map_number=args.map_number,
        ))

    elif args.command == "list-disputes":
        print(list_disputes(
            status=args.status,
            match_id=args.match,
            team_id=args.team,
        ))

    elif args.command == "show-dispute":
        print(get_dispute(args.dispute_id))

    elif args.command == "review-dispute":
        print(start_dispute_review(args.dispute_id))

    elif args.command == "resolve-dispute":
        print(resolve_dispute(
            args.dispute_id, args.resolution, args.resolved_by
        ))

    elif args.command == "reject-dispute":
        print(reject_dispute(
            args.dispute_id, args.reason, args.resolved_by
        ))

    elif args.command == "uphold-dispute":
        print(uphold_dispute(args.dispute_id, args.resolved_by))

    elif args.command == "reopen-dispute":
        print(reopen_dispute(args.dispute_id))

    # Module 7: Match Scheduling
    elif args.command == "schedule-match":
        print(schedule_match(
            args.match_id,
            args.date,
            args.time,
            venue=args.venue,
            timezone=args.timezone,
            notes=args.notes,
            team_regions=(
                load_team_regions(args.team_regions)
                if args.team_regions is not None else None
            ),
            regional_ping_table=(
                load_regional_ping_table(args.ping_table)
                if args.ping_table is not None else None
            ),
        ))

    elif args.command == "show-schedule":
        print(get_schedule(args.match_id))

    elif args.command == "list-schedule":
        print(list_schedule(
            status=args.status,
            scheduled_date=args.date,
        ))

    elif args.command == "reschedule-match":
        print(reschedule_match(
            args.match_id,
            args.date,
            args.time,
            venue=args.venue,
        ))

    elif args.command == "cancel-schedule":
        print(cancel_schedule(args.match_id))


if __name__ == "__main__":
    main()
