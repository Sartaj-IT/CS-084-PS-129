from pathlib import Path


BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"

TEAMS_CSV = DATA_DIR / "teams.csv"
PLAYERS_CSV = DATA_DIR / "players.csv"
TEAM_PENALTIES_CSV = DATA_DIR / "team_penalties.csv"
PLAYER_PAYOUTS_CSV = DATA_DIR / "player_payouts.csv"
TEAM_PAYOUT_SUMMARIES_CSV = DATA_DIR / "team_payout_summaries.csv"

