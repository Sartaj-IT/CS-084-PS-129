"""Generate fictional, assignment-safe team and player CSV data for the demo."""

import argparse
import csv
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_OUTPUT_DIR = ROOT / "examples" / "demo_data"
TEAM_FIELDS = [
    "team_id",
    "team_name",
    "sport",
    "city",
    "registered",
    "roster_locked",
    "substitute_swaps",
    "organisation",
]
PLAYER_FIELDS = ["player_id", "player_name", "team_id", "age", "eligible", "role"]


def _write_csv(path: Path, fields: list[str], rows: list[dict]) -> None:
    with path.open("w", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


def generate_demo_data(output_dir: Path, *, overwrite: bool = False) -> tuple[Path, Path]:
    """Create 16 fictional teams with five eligible main players apiece."""
    output_dir = Path(output_dir).expanduser().resolve()
    if output_dir.exists() and any(output_dir.iterdir()) and not overwrite:
        raise FileExistsError(
            f"Refusing to overwrite non-empty demo directory: {output_dir}"
        )
    output_dir.mkdir(parents=True, exist_ok=True)

    teams = []
    players = []
    for team_number in range(1, 17):
        team_id = f"DEMO{team_number:02}"
        teams.append({
            "team_id": team_id,
            "team_name": f"Sample Team {team_number:02}",
            "sport": "Esports",
            "city": "Sample City",
            "registered": "true",
            "roster_locked": "false",
            "substitute_swaps": "0",
            "organisation": f"Sample Organisation {team_number:02}",
        })
        for player_number in range(1, 6):
            player_id = f"{team_id}-P{player_number}"
            players.append({
                "player_id": player_id,
                "player_name": f"Sample Player {team_number:02}-{player_number}",
                "team_id": team_id,
                "age": "20",
                "eligible": "true",
                "role": "main",
            })

    teams_path = output_dir / "teams.csv"
    players_path = output_dir / "players.csv"
    _write_csv(teams_path, TEAM_FIELDS, teams)
    _write_csv(players_path, PLAYER_FIELDS, players)
    return teams_path, players_path


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR)
    parser.add_argument(
        "--overwrite",
        action="store_true",
        help="Replace the two demo CSVs in the selected demo directory",
    )
    args = parser.parse_args()
    teams_path, players_path = generate_demo_data(
        args.output_dir, overwrite=args.overwrite
    )
    print(f"Generated {teams_path}")
    print(f"Generated {players_path}")


if __name__ == "__main__":
    main()
