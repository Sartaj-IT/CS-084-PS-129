"""Run a synthetic tournament entirely in a temporary CSV data directory."""

import argparse
import csv
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from datetime import date


ROOT = Path(__file__).resolve().parents[1]
SAMPLE_DATA_DIR = ROOT / "examples" / "demo_data"


def _read_csv(path: Path) -> list[dict]:
    with path.open("r", newline="", encoding="utf-8") as file:
        return list(csv.DictReader(file))


def _run_cli(data_dir: Path, *arguments: str) -> str:
    environment = os.environ.copy()
    environment["CS084_DATA_DIR"] = str(data_dir)
    command = [sys.executable, str(ROOT / "main.py"), *arguments]
    result = subprocess.run(
        command,
        cwd=ROOT,
        env=environment,
        capture_output=True,
        text=True,
    )
    if result.returncode:
        raise RuntimeError(
            f"CLI command failed: {' '.join(arguments)}\n"
            f"{result.stdout}{result.stderr}"
        )
    return result.stdout.strip()


def _prepare_data_dir(data_dir: Path) -> None:
    data_dir = data_dir.expanduser().resolve()
    if data_dir.exists() and any(data_dir.iterdir()):
        raise FileExistsError(
            f"Refusing to overwrite non-empty demo data directory: {data_dir}"
        )
    data_dir.mkdir(parents=True, exist_ok=True)
    for filename in ("teams.csv", "players.csv"):
        shutil.copy2(SAMPLE_DATA_DIR / filename, data_dir / filename)


def run_demo(data_dir: Path) -> tuple[str, str]:
    _prepare_data_dir(data_dir)
    teams = _read_csv(data_dir / "teams.csv")
    team_ids = [row["team_id"] for row in teams]

    for team_id in team_ids:
        _run_cli(data_dir, "lock-roster", team_id)

    rating_args = ",".join(
        f"{team_id}={100 - index}" for index, team_id in enumerate(team_ids)
    )
    qualifier_args = ",".join(
        f"{team_id}={80 - index}" for index, team_id in enumerate(team_ids)
    )
    _run_cli(
        data_dir,
        "seed-weighted",
        "--ratings",
        rating_args,
        "--qualifier-points",
        qualifier_args,
    )
    _run_cli(
        data_dir,
        "generate-groups",
        "--group-size",
        "4",
        "--num-groups",
        "4",
        "--require-eligible",
    )
    _run_cli(data_dir, "init-standings")

    group_rows = _read_csv(data_dir / "groups.csv")
    grouped = {}
    for row in group_rows:
        if row["is_bye"].lower() != "true":
            grouped.setdefault(row["group_name"], []).append(row["team_id"])

    match_counter = 0
    replay_match = None
    replay_pair = None
    for group_name in sorted(grouped):
        members = grouped[group_name]
        for index, team_a in enumerate(members):
            for team_b in members[index + 1:]:
                match_counter += 1
                match_id = f"DEMO-G-{match_counter:02}"
                if replay_match is None:
                    replay_match = match_id
                    replay_pair = (team_a, team_b)
                    _run_cli(
                        data_dir,
                        "create-match",
                        match_id,
                        team_a,
                        team_b,
                        "--stage",
                        "group",
                        "--group",
                        group_name,
                    )
                    _run_cli(
                        data_dir, "record-map-result", match_id, "1", team_a
                    )
                    _run_cli(
                        data_dir, "record-map-result", match_id, "2", team_a
                    )
                else:
                    _run_cli(
                        data_dir,
                        "record-group-result",
                        match_id,
                        team_a,
                        team_b,
                        "2",
                        "0",
                        "--group",
                        group_name,
                    )

    if replay_match is None or replay_pair is None:
        raise RuntimeError("The sample data did not create a group match")

    _run_cli(
        data_dir,
        "create-dispute",
        replay_match,
        replay_pair[0],
        "Sample map result review",
        "--map-number",
        "1",
    )
    disputes = _read_csv(data_dir / "disputes.csv")
    dispute_id = disputes[-1]["dispute_id"]
    _run_cli(data_dir, "review-dispute", dispute_id)
    _run_cli(data_dir, "uphold-dispute", dispute_id, "Sample Admin")
    _run_cli(
        data_dir,
        "record-map-result",
        replay_match,
        "1",
        replay_pair[1],
        "--source",
        "replay",
    )
    _run_cli(
        data_dir,
        "record-map-result",
        replay_match,
        "2",
        replay_pair[1],
        "--source",
        "replay",
    )

    _run_cli(data_dir, "generate-bracket", "--from-seeds")
    advancement_count = 0
    while True:
        bracket_rows = _read_csv(data_dir / "brackets.csv")
        ready = next(
            (row for row in bracket_rows if row["status"] == "ready"),
            None,
        )
        if ready is None:
            break
        _run_cli(
            data_dir,
            "advance-bracket",
            ready["match_id"],
            ready["team_a"],
            "--score-a",
            "2",
            "--score-b",
            "0",
        )
        advancement_count += 1
        if advancement_count > 40:
            raise RuntimeError("Bracket did not complete within the safety limit")

    final = next(
        (row for row in _read_csv(data_dir / "brackets.csv")
         if row["match_id"] == "GF1"),
        None,
    )
    if final is None or final["status"] != "completed":
        raise RuntimeError("Grand Final did not complete")
    champion = final["winner_id"]

    players = [
        row["player_id"] for row in _read_csv(data_dir / "players.csv")
        if row["team_id"] == champion
    ]
    player_maps = ",".join(f"{player_id}=20" for player_id in players)
    payout = _run_cli(
        data_dir,
        "payout",
        champion,
        "2000000",
        "15",
        "--final-date",
        date.today().isoformat(),
        "--player-maps",
        player_maps,
        "--team-map-total",
        "20",
    )
    _run_cli(data_dir, "workflow-status")
    return champion, payout


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--data-dir",
        type=Path,
        help="Keep generated tournament state in this new or empty directory",
    )
    args = parser.parse_args()

    if args.data_dir is not None:
        champion, payout = run_demo(args.data_dir)
        print(f"Demo data retained at: {args.data_dir.expanduser().resolve()}")
    else:
        with tempfile.TemporaryDirectory(prefix="cs084-demo-") as directory:
            champion, payout = run_demo(Path(directory) / "data")

    print(f"Champion: {champion}")
    print(f"Final payout statement: {payout}")


if __name__ == "__main__":
    main()
