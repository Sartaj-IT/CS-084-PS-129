import os
from pathlib import Path


BASE_DIR = Path(__file__).resolve().parent
_configured_data_dir = os.environ.get("CS084_DATA_DIR", "").strip()
DATA_DIR = (
    Path(_configured_data_dir).expanduser().resolve()
    if _configured_data_dir
    else BASE_DIR / "data"
)

TEAMS_CSV = DATA_DIR / "teams.csv"
PLAYERS_CSV = DATA_DIR / "players.csv"
TEAM_PENALTIES_CSV = DATA_DIR / "team_penalties.csv"
PLAYER_PAYOUTS_CSV = DATA_DIR / "player_payouts.csv"
TEAM_PAYOUT_SUMMARIES_CSV = DATA_DIR / "team_payout_summaries.csv"
SEEDS_CSV = DATA_DIR / "seeds.csv"
GROUPS_CSV = DATA_DIR / "groups.csv"
STANDINGS_CSV = DATA_DIR / "standings.csv"
STANDINGS_MATCHES_CSV = DATA_DIR / "standings_matches.csv"
BRACKET_CSV = DATA_DIR / "brackets.csv"
MATCHES_CSV = DATA_DIR / "matches.csv"
DISPUTES_CSV = DATA_DIR / "disputes.csv"
SCHEDULE_CSV = DATA_DIR / "schedule.csv"
MATCH_RULE_EVENTS_CSV = DATA_DIR / "match_rule_events.csv"
MAP_RESULTS_CSV = DATA_DIR / "map_results.csv"


