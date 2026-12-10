import csv
from datetime import datetime, timezone
import math
from pathlib import Path

from config import SEEDS_CSV
from modules.eligibility import check_team_eligibility
from modules.penalties import is_cheating_disqualified
from modules.registration import get_team


SEED_FIELDS = ["team_id", "seed", "method", "ranking_score", "updated_at"]
VALID_METHODS = {"manual", "ranking", "performance", "weighted"}


def _ensure_file(path: Path) -> None:
    """Create the seeds CSV file with headers if it does not exist."""
    path.parent.mkdir(parents=True, exist_ok=True)
    if not path.exists():
        with path.open("w", newline="", encoding="utf-8") as handle:
            csv.DictWriter(handle, fieldnames=SEED_FIELDS).writeheader()


def _read_raw(path: Path) -> list[dict]:
    """Read raw CSV seed records."""
    _ensure_file(path)
    with path.open("r", newline="", encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def _write_raw(path: Path, rows: list[dict]) -> None:
    """Write normalized seed rows sorted by seed ascending."""
    _ensure_file(path)
    sorted_rows = sorted(rows, key=lambda row: (int(row["seed"]), row["team_id"]))
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=SEED_FIELDS)
        writer.writeheader()
        writer.writerows(sorted_rows)


def _normalize_row(row: dict) -> dict:
    """Convert a CSV row dict into Python-typed seed metadata."""
    raw_score = row.get("ranking_score", "")
    ranking_score = float(raw_score) if raw_score not in ("", None) else None
    return {
        "team_id": row["team_id"],
        "seed": int(row["seed"]),
        "method": row.get("method", "manual") or "manual",
        "ranking_score": ranking_score,
        "updated_at": row.get("updated_at", ""),
    }


def _to_csv_row(record: dict) -> dict:
    """Convert a normalized seed record to CSV-serializable strings."""
    score = record.get("ranking_score")
    return {
        "team_id": str(record["team_id"]),
        "seed": str(record["seed"]),
        "method": str(record["method"]),
        "ranking_score": "" if score is None else str(score),
        "updated_at": str(record.get("updated_at", "")),
    }


def _validate_team_id(
    team_id: str,
    *,
    require_eligible: bool = False,
    final_lan: bool = False,
) -> str:
    """Validate team existence, disqualification status, and optional eligibility."""
    if team_id is None:
        raise ValueError("Team ID is required")
    cleaned = str(team_id).strip()
    if not cleaned:
        raise ValueError("Team ID is required")
    if get_team(cleaned) is None:
        raise KeyError(f"Team does not exist: {cleaned}")
    if is_cheating_disqualified(cleaned):
        raise ValueError(f"Disqualified team cannot be seeded: {cleaned}")
    if require_eligible:
        eligibility = check_team_eligibility(cleaned, final_lan=final_lan)
        if not eligibility["eligible"]:
            raise ValueError(
                f"Team {cleaned} is not eligible for seeding: {eligibility['reason']}"
            )
    return cleaned


def _validate_seed_number(seed: int) -> int:
    """Validate that a seed is a positive integer (>= 1)."""
    if isinstance(seed, bool) or not isinstance(seed, int) or seed < 1:
        raise ValueError("Seed must be a positive integer (>= 1)")
    return seed


def _validate_finite_number(value: int | float, field_name: str = "score") -> float:
    """Validate a finite non-boolean numeric value."""
    if isinstance(value, bool):
        raise ValueError(f"{field_name} must be a finite number")
    try:
        numeric = float(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{field_name} must be a finite number") from exc
    if not math.isfinite(numeric):
        raise ValueError(f"{field_name} must be a finite number")
    return numeric


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def assign_manual_seed(
    team_id: str,
    seed: int,
    *,
    require_eligible: bool = False,
    final_lan: bool = False,
    overwrite: bool = False,
) -> dict:
    """Assign a manual seed to a single registered team."""
    cleaned_id = _validate_team_id(
        team_id, require_eligible=require_eligible, final_lan=final_lan
    )
    validated_seed = _validate_seed_number(seed)

    rows = [_normalize_row(row) for row in _read_raw(SEEDS_CSV)]
    existing_team = next((row for row in rows if row["team_id"] == cleaned_id), None)
    if existing_team is not None and not overwrite:
        raise ValueError(f"Team {cleaned_id} already has a seed")

    conflicting_seed = next(
        (
            row
            for row in rows
            if row["seed"] == validated_seed and row["team_id"] != cleaned_id
        ),
        None,
    )
    if conflicting_seed is not None:
        raise ValueError(
            f"Seed {validated_seed} is already assigned to team {conflicting_seed['team_id']}"
        )

    record = {
        "team_id": cleaned_id,
        "seed": validated_seed,
        "method": "manual",
        "ranking_score": None,
        "updated_at": _now_iso(),
    }
    remaining = [row for row in rows if row["team_id"] != cleaned_id]
    remaining.append(record)
    _write_raw(SEEDS_CSV, [_to_csv_row(item) for item in remaining])
    return record


def assign_manual_seeds(
    seed_assignments: dict[str, int] | list[tuple[str, int]],
    *,
    require_eligible: bool = False,
    final_lan: bool = False,
    replace_existing: bool = True,
    contiguous: bool = False,
) -> list[dict]:
    """Assign manual seeds to multiple teams atomically."""
    if isinstance(seed_assignments, dict):
        items = list(seed_assignments.items())
    elif isinstance(seed_assignments, list):
        items = list(seed_assignments)
    else:
        raise ValueError("seed_assignments must be a dict or list of (team_id, seed) tuples")

    if not items:
        raise ValueError("At least one seed assignment is required")

    timestamp = _now_iso()
    seen_teams: set[str] = set()
    seen_seeds: set[int] = set()
    new_records: list[dict] = []

    for entry in items:
        if not isinstance(entry, (tuple, list)) or len(entry) != 2:
            raise ValueError("Each seed assignment must be a (team_id, seed) pair")
        raw_team_id, raw_seed = entry
        cleaned_id = _validate_team_id(
            raw_team_id, require_eligible=require_eligible, final_lan=final_lan
        )
        validated_seed = _validate_seed_number(raw_seed)

        if cleaned_id in seen_teams:
            raise ValueError(f"Duplicate team ID in seed assignments: {cleaned_id}")
        if validated_seed in seen_seeds:
            raise ValueError(f"Duplicate seed number in seed assignments: {validated_seed}")

        seen_teams.add(cleaned_id)
        seen_seeds.add(validated_seed)
        new_records.append(
            {
                "team_id": cleaned_id,
                "seed": validated_seed,
                "method": "manual",
                "ranking_score": None,
                "updated_at": timestamp,
            }
        )

    if replace_existing:
        final_records = new_records
    else:
        existing = [_normalize_row(row) for row in _read_raw(SEEDS_CSV)]
        for row in existing:
            if row["team_id"] in seen_teams:
                raise ValueError(f"Team {row['team_id']} already has a seed")
            if row["seed"] in seen_seeds:
                raise ValueError(
                    f"Seed {row['seed']} is already assigned to team {row['team_id']}"
                )
        final_records = existing + new_records

    if contiguous:
        seeds_sorted = sorted(row["seed"] for row in final_records)
        if seeds_sorted != list(range(1, len(final_records) + 1)):
            raise ValueError("Seeds must be contiguous starting from 1")

    final_records.sort(key=lambda row: (row["seed"], row["team_id"]))
    _write_raw(SEEDS_CSV, [_to_csv_row(item) for item in final_records])
    return final_records


def _extract_ranking_entries(
    rankings: dict[str, int | float] | list[dict] | list[tuple[str, int | float]],
) -> list[tuple[str, float]]:
    """Parse flexible ranking inputs into (team_id, numeric_value) pairs."""
    if isinstance(rankings, dict):
        return [
            (team_id, _validate_finite_number(score, "ranking_score"))
            for team_id, score in rankings.items()
        ]
    if not isinstance(rankings, list):
        raise ValueError("rankings must be a dict, list of tuples, or list of dicts")

    parsed: list[tuple[str, float]] = []
    for item in rankings:
        if isinstance(item, dict):
            if "team_id" not in item:
                raise ValueError("Ranking record must include 'team_id'")
            value = None
            for key in ("ranking_score", "score", "rating", "points", "rank", "ranking"):
                if key in item and item[key] is not None:
                    value = item[key]
                    break
            if value is None:
                raise ValueError(
                    "Ranking record must include a numeric score, rating, points, or rank"
                )
            parsed.append(
                (item["team_id"], _validate_finite_number(value, "ranking_score"))
            )
        elif isinstance(item, (tuple, list)) and len(item) == 2:
            parsed.append(
                (item[0], _validate_finite_number(item[1], "ranking_score"))
            )
        else:
            raise ValueError("Invalid ranking entry format")
    return parsed


def seed_by_ranking(
    rankings: dict[str, int | float] | list[dict] | list[tuple[str, int | float]],
    *,
    higher_is_better: bool = True,
    require_eligible: bool = False,
    final_lan: bool = False,
    replace_existing: bool = True,
) -> list[dict]:
    """Deterministically assign seeds from team rankings or ratings."""
    entries = _extract_ranking_entries(rankings)
    if not entries:
        raise ValueError("At least one team ranking is required for seeding")

    seen_teams: set[str] = set()
    validated_entries: list[tuple[str, float]] = []
    for raw_team_id, score in entries:
        cleaned_id = _validate_team_id(
            raw_team_id, require_eligible=require_eligible, final_lan=final_lan
        )
        if cleaned_id in seen_teams:
            raise ValueError(f"Duplicate team ID in rankings: {cleaned_id}")
        seen_teams.add(cleaned_id)
        validated_entries.append((cleaned_id, score))

    # Deterministic ordering: tie-break equal rankings by team_id ascending.
    if higher_is_better:
        validated_entries.sort(key=lambda item: (-item[1], item[0]))
    else:
        validated_entries.sort(key=lambda item: (item[1], item[0]))

    return _assign_ranked_seeds(
        validated_entries, method="ranking", replace_existing=replace_existing
    )


def _assign_ranked_seeds(
    entries: list[tuple[str, float]],
    *,
    method: str,
    replace_existing: bool,
) -> list[dict]:
    """Persist already-sorted scores as sequential seeds."""
    team_ids = {team_id for team_id, _ in entries}
    existing = (
        [] if replace_existing else [_normalize_row(row) for row in _read_raw(SEEDS_CSV)]
    )
    for row in existing:
        if row["team_id"] in team_ids:
            raise ValueError(f"Team {row['team_id']} already has a seed")

    used_seeds = {row["seed"] for row in existing}
    next_seed = 1
    timestamp = _now_iso()
    new_records: list[dict] = []
    for team_id, score in entries:
        while next_seed in used_seeds:
            next_seed += 1
        used_seeds.add(next_seed)
        new_records.append(
            {
                "team_id": team_id,
                "seed": next_seed,
                "method": method,
                "ranking_score": score,
                "updated_at": timestamp,
            }
        )
        next_seed += 1

    final_records = sorted(
        existing + new_records, key=lambda row: (row["seed"], row["team_id"])
    )
    _write_raw(SEEDS_CSV, [_to_csv_row(item) for item in final_records])
    return final_records


def seed_by_weighted_score(
    rating_rank_points: dict[str, int | float],
    qualifier_points: dict[str, int | float],
    *,
    require_eligible: bool = False,
    final_lan: bool = False,
    replace_existing: bool = True,
) -> list[dict]:
    """Seed teams by 60% rating-rank points and 40% qualifier points."""
    if not isinstance(rating_rank_points, dict) or not isinstance(qualifier_points, dict):
        raise ValueError("Rating-rank and qualifier points must be team-to-points dictionaries")
    if not rating_rank_points or not qualifier_points:
        raise ValueError("Rating-rank and qualifier points cannot be empty")

    normalized_ratings: dict[str, float] = {}
    normalized_qualifiers: dict[str, float] = {}
    for raw_team_id, value in rating_rank_points.items():
        team_id = _validate_team_id(
            raw_team_id, require_eligible=require_eligible, final_lan=final_lan
        )
        if team_id in normalized_ratings:
            raise ValueError(f"Duplicate team ID in rating-rank points: {team_id}")
        normalized_ratings[team_id] = _validate_finite_number(
            value, "rating_rank_points"
        )

    for raw_team_id, value in qualifier_points.items():
        team_id = _validate_team_id(
            raw_team_id, require_eligible=require_eligible, final_lan=final_lan
        )
        if team_id in normalized_qualifiers:
            raise ValueError(f"Duplicate team ID in qualifier points: {team_id}")
        normalized_qualifiers[team_id] = _validate_finite_number(
            value, "qualifier_points"
        )

    if normalized_ratings.keys() != normalized_qualifiers.keys():
        raise ValueError(
            "Every team must have both rating-rank points and qualifier points"
        )

    entries = [
        (
            team_id,
            0.6 * normalized_ratings[team_id]
            + 0.4 * normalized_qualifiers[team_id],
        )
        for team_id in normalized_ratings
    ]
    entries.sort(key=lambda item: (-item[1], item[0]))
    return _assign_ranked_seeds(
        entries, method="weighted", replace_existing=replace_existing
    )


def _normalize_performance_input(
    performance_stats: dict[str, dict] | list[dict],
) -> list[tuple[str, dict]]:
    """Parse dict or list-of-dict performance records into (team_id, stats) pairs."""
    if isinstance(performance_stats, dict):
        items = list(performance_stats.items())
    elif isinstance(performance_stats, list):
        items = []
        for entry in performance_stats:
            if not isinstance(entry, dict) or "team_id" not in entry:
                raise ValueError("Each performance entry must be a dict with 'team_id'")
            items.append((entry["team_id"], entry))
    else:
        raise ValueError("performance_stats must be a dict or list of dicts")
    return items


def seed_by_performance(
    performance_stats: dict[str, dict] | list[dict],
    *,
    win_points: int = 3,
    draw_points: int = 1,
    require_eligible: bool = False,
    final_lan: bool = False,
    replace_existing: bool = True,
) -> list[dict]:
    """Deterministically assign seeds from match performance metrics.

    Ranks teams by: points desc, win_rate desc, score_diff desc, scores_for desc,
    and team_id asc for deterministic tie-breaking.
    """
    entries = _normalize_performance_input(performance_stats)
    if not entries:
        raise ValueError("At least one team performance record is required")

    seen_teams: set[str] = set()
    scored_entries: list[tuple[tuple[float, float, float, float, str], str, float]] = []

    for raw_team_id, stats in entries:
        if not isinstance(stats, dict):
            raise ValueError("Performance stats for each team must be a dictionary")
        cleaned_id = _validate_team_id(
            raw_team_id, require_eligible=require_eligible, final_lan=final_lan
        )
        if cleaned_id in seen_teams:
            raise ValueError(f"Duplicate team ID in performance stats: {cleaned_id}")
        seen_teams.add(cleaned_id)

        wins = _validate_finite_number(stats.get("wins", 0), "wins")
        losses = _validate_finite_number(stats.get("losses", 0), "losses")
        draws = _validate_finite_number(stats.get("draws", 0), "draws")
        if wins < 0 or losses < 0 or draws < 0:
            raise ValueError("Wins, losses, and draws cannot be negative")

        matches_played = wins + losses + draws
        if "win_rate" in stats and stats["win_rate"] is not None:
            win_rate = _validate_finite_number(stats["win_rate"], "win_rate")
            if win_rate < 0 or win_rate > 1:
                raise ValueError("win_rate must be between 0 and 1")
        else:
            win_rate = (wins / matches_played) if matches_played > 0 else 0.0

        if "points" in stats and stats["points"] is not None:
            points = _validate_finite_number(stats["points"], "points")
        else:
            points = wins * win_points + draws * draw_points

        scores_for = _validate_finite_number(stats.get("scores_for", 0), "scores_for")
        scores_against = _validate_finite_number(
            stats.get("scores_against", 0), "scores_against"
        )
        if "score_diff" in stats and stats["score_diff"] is not None:
            score_diff = _validate_finite_number(stats["score_diff"], "score_diff")
        else:
            score_diff = scores_for - scores_against

        sort_key = (-points, -win_rate, -score_diff, -scores_for, cleaned_id)
        scored_entries.append((sort_key, cleaned_id, points))

    scored_entries.sort(key=lambda item: item[0])

    existing = (
        [] if replace_existing else [_normalize_row(row) for row in _read_raw(SEEDS_CSV)]
    )
    for row in existing:
        if row["team_id"] in seen_teams:
            raise ValueError(f"Team {row['team_id']} already has a seed")

    used_seeds = {row["seed"] for row in existing}
    next_seed = 1
    timestamp = _now_iso()
    new_records: list[dict] = []
    for _, cleaned_id, points in scored_entries:
        while next_seed in used_seeds:
            next_seed += 1
        used_seeds.add(next_seed)
        new_records.append(
            {
                "team_id": cleaned_id,
                "seed": next_seed,
                "method": "performance",
                "ranking_score": points,
                "updated_at": timestamp,
            }
        )
        next_seed += 1

    final_records = sorted(
        existing + new_records, key=lambda row: (row["seed"], row["team_id"])
    )
    _write_raw(SEEDS_CSV, [_to_csv_row(item) for item in final_records])
    return final_records


def get_team_seed(team_id: str) -> dict | None:
    """Return the seed record for a given team, or None if not seeded."""
    if team_id is None:
        return None
    cleaned = str(team_id).strip()
    if not cleaned:
        return None
    for row in _read_raw(SEEDS_CSV):
        if row["team_id"] == cleaned:
            return _normalize_row(row)
    return None


def list_seeds() -> list[dict]:
    """Return all seed records sorted deterministically by seed ascending."""
    records = [_normalize_row(row) for row in _read_raw(SEEDS_CSV)]
    records.sort(key=lambda row: (row["seed"], row["team_id"]))
    return records


def remove_seed(team_id: str) -> bool:
    """Remove a team's seed record if present. Returns True if removed."""
    if team_id is None or not str(team_id).strip():
        raise ValueError("Team ID is required")
    cleaned = str(team_id).strip()
    rows = _read_raw(SEEDS_CSV)
    remaining = [row for row in rows if row["team_id"] != cleaned]
    if len(remaining) == len(rows):
        return False
    _write_raw(SEEDS_CSV, remaining)
    return True


def clear_seeds() -> None:
    """Remove all seed records from the seeds CSV."""
    _write_raw(SEEDS_CSV, [])


def validate_seeds(
    team_ids: list[str] | None = None,
    *,
    require_contiguous: bool = False,
) -> dict:
    """Validate persisted seeds for duplicates, registration, and optional completeness."""
    records = list_seeds()
    errors: list[str] = []
    seen_teams: set[str] = set()
    seen_seeds: set[int] = set()

    for record in records:
        team_id = record["team_id"]
        seed = record["seed"]
        if team_id in seen_teams:
            errors.append(f"Duplicate team ID: {team_id}")
        seen_teams.add(team_id)

        if seed < 1:
            errors.append(f"Invalid seed {seed} for team {team_id}")
        elif seed in seen_seeds:
            errors.append(f"Duplicate seed number: {seed}")
        seen_seeds.add(seed)

        if get_team(team_id) is None:
            errors.append(f"Unregistered team in seeds: {team_id}")

    if require_contiguous and records:
        expected = list(range(1, len(records) + 1))
        if sorted(seen_seeds) != expected:
            errors.append("Seeds are not contiguous starting from 1")

    if team_ids is not None:
        missing = [str(tid).strip() for tid in team_ids if str(tid).strip() not in seen_teams]
        if missing:
            errors.append(f"Unseeded teams: {', '.join(missing)}")

    return {
        "valid": len(errors) == 0,
        "count": len(records),
        "errors": errors,
    }
