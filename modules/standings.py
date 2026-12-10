import csv
from datetime import datetime, timezone
import os
from pathlib import Path
import tempfile

import config
from config import STANDINGS_CSV, STANDINGS_MATCHES_CSV
from modules.groups import _group_sort_key, _normalize_group_name, get_group, list_groups
from modules.penalties import is_cheating_disqualified
from modules.registration import get_team
from modules.seeding import get_team_seed


DEFAULT_WIN_POINTS = 3
DEFAULT_DRAW_POINTS = 1
DEFAULT_LOSS_POINTS = 0
DEFAULT_QUALIFY_COUNT = 2
DEFAULT_TIEBREAKER_ORDER = (
    "points",
    "head_to_head",
    "score_diff",
    "scores_for",
    "seed",
    "team_id",
)
VALID_TIEBREAKERS = set(DEFAULT_TIEBREAKER_ORDER)

STANDINGS_FIELDS = [
    "group_name",
    "team_id",
    "seed",
    "matches_played",
    "wins",
    "losses",
    "draws",
    "points",
    "scores_for",
    "scores_against",
    "score_diff",
    "disqualified",
    "rank",
    "qualified",
    "updated_at",
]

STANDINGS_MATCH_FIELDS = [
    "match_id",
    "group_name",
    "team_a",
    "team_b",
    "score_a",
    "score_b",
    "winner_id",
    "is_draw",
    "is_forfeit",
    "recorded_at",
]


def _standings_path() -> Path:
    return STANDINGS_CSV


def _matches_path() -> Path:
    # Keep match history isolated alongside STANDINGS_CSV if tests only monkeypatch STANDINGS_CSV.
    if (
        STANDINGS_MATCHES_CSV == config.STANDINGS_MATCHES_CSV
        and STANDINGS_CSV != config.STANDINGS_CSV
    ):
        return STANDINGS_CSV.with_name("standings_matches.csv")
    return STANDINGS_MATCHES_CSV


def _ensure_file(path: Path, fields: list[str]) -> None:
    """Create a CSV file with headers if it does not exist."""
    path.parent.mkdir(parents=True, exist_ok=True)
    if not path.exists():
        with path.open("w", newline="", encoding="utf-8") as handle:
            csv.DictWriter(handle, fieldnames=fields).writeheader()


def _read_raw(path: Path, fields: list[str]) -> list[dict]:
    """Read raw CSV rows."""
    _ensure_file(path, fields)
    with path.open("r", newline="", encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def _atomic_write_pair(
    matches_rows: list[dict],
    standings_rows: list[dict],
) -> None:
    """Atomically write both matches history and standings CSVs together."""
    m_path = _matches_path()
    s_path = _standings_path()
    m_path.parent.mkdir(parents=True, exist_ok=True)
    s_path.parent.mkdir(parents=True, exist_ok=True)

    m_tmp: str | None = None
    s_tmp: str | None = None
    m_backup: bytes | None = m_path.read_bytes() if m_path.exists() else None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            newline="",
            encoding="utf-8",
            dir=m_path.parent,
            prefix=".standings_matches_",
            suffix=".tmp",
            delete=False,
        ) as handle:
            m_tmp = handle.name
            writer = csv.DictWriter(handle, fieldnames=STANDINGS_MATCH_FIELDS)
            writer.writeheader()
            writer.writerows(matches_rows)
            handle.flush()
            os.fsync(handle.fileno())

        with tempfile.NamedTemporaryFile(
            mode="w",
            newline="",
            encoding="utf-8",
            dir=s_path.parent,
            prefix=".standings_",
            suffix=".tmp",
            delete=False,
        ) as handle:
            s_tmp = handle.name
            writer = csv.DictWriter(handle, fieldnames=STANDINGS_FIELDS)
            writer.writeheader()
            writer.writerows(standings_rows)
            handle.flush()
            os.fsync(handle.fileno())

        os.replace(m_tmp, m_path)
        m_tmp = None
        try:
            os.replace(s_tmp, s_path)
            s_tmp = None
        except Exception:
            if m_backup is not None:
                m_path.write_bytes(m_backup)
            raise
    except Exception:
        for leftover in (m_tmp, s_tmp):
            if leftover is not None and os.path.exists(leftover):
                os.unlink(leftover)
        raise


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _validate_non_negative_int(value: int, field_name: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ValueError(f"{field_name} must be a non-negative integer")
    return value


def _validate_tiebreaker_order(
    tiebreaker_order: tuple[str, ...] | list[str] | None,
) -> tuple[str, ...]:
    if tiebreaker_order is None:
        return DEFAULT_TIEBREAKER_ORDER
    if not isinstance(tiebreaker_order, (list, tuple)) or not tiebreaker_order:
        raise ValueError("tiebreaker_order must be a non-empty list or tuple")
    cleaned: list[str] = []
    seen: set[str] = set()
    for item in tiebreaker_order:
        key = str(item).strip()
        if key not in VALID_TIEBREAKERS:
            raise ValueError(f"Unsupported tiebreaker criterion: {item}")
        if key in seen:
            raise ValueError(f"Duplicate tiebreaker criterion: {key}")
        seen.add(key)
        cleaned.append(key)
    return tuple(cleaned)


def _normalize_standing_row(row: dict) -> dict:
    raw_seed = row.get("seed", "")
    return {
        "group_name": row["group_name"],
        "team_id": row["team_id"],
        "seed": int(raw_seed) if raw_seed not in ("", None) else 999999,
        "matches_played": int(row["matches_played"]),
        "wins": int(row["wins"]),
        "losses": int(row["losses"]),
        "draws": int(row["draws"]),
        "points": int(row["points"]),
        "scores_for": int(row["scores_for"]),
        "scores_against": int(row["scores_against"]),
        "score_diff": int(row["score_diff"]),
        "disqualified": str(row.get("disqualified", "false")).lower() == "true",
        "rank": int(row["rank"]),
        "qualified": str(row.get("qualified", "false")).lower() == "true",
        "updated_at": row.get("updated_at", ""),
    }


def _to_standing_csv_row(rec: dict) -> dict:
    return {
        "group_name": str(rec["group_name"]),
        "team_id": str(rec["team_id"]),
        "seed": "" if rec["seed"] is None else str(rec["seed"]),
        "matches_played": str(rec["matches_played"]),
        "wins": str(rec["wins"]),
        "losses": str(rec["losses"]),
        "draws": str(rec["draws"]),
        "points": str(rec["points"]),
        "scores_for": str(rec["scores_for"]),
        "scores_against": str(rec["scores_against"]),
        "score_diff": str(rec["score_diff"]),
        "disqualified": "true" if rec["disqualified"] else "false",
        "rank": str(rec["rank"]),
        "qualified": "true" if rec["qualified"] else "false",
        "updated_at": str(rec.get("updated_at", "")),
    }


def _normalize_match_row(row: dict) -> dict:
    return {
        "match_id": row["match_id"],
        "group_name": row["group_name"],
        "team_a": row["team_a"],
        "team_b": row["team_b"],
        "score_a": int(row["score_a"]),
        "score_b": int(row["score_b"]),
        "winner_id": row.get("winner_id", ""),
        "is_draw": str(row.get("is_draw", "false")).lower() == "true",
        "is_forfeit": str(row.get("is_forfeit", "false")).lower() == "true",
        "recorded_at": row.get("recorded_at", ""),
    }


def _to_match_csv_row(rec: dict) -> dict:
    return {
        "match_id": str(rec["match_id"]),
        "group_name": str(rec["group_name"]),
        "team_a": str(rec["team_a"]),
        "team_b": str(rec["team_b"]),
        "score_a": str(rec["score_a"]),
        "score_b": str(rec["score_b"]),
        "winner_id": str(rec.get("winner_id", "")),
        "is_draw": "true" if rec["is_draw"] else "false",
        "is_forfeit": "true" if rec["is_forfeit"] else "false",
        "recorded_at": str(rec.get("recorded_at", "")),
    }


def _head_to_head_metrics(
    tied_teams: set[str],
    group_matches: list[dict],
    disqualified_teams: set[str],
    *,
    win_points: int,
    draw_points: int,
    loss_points: int,
) -> dict[str, tuple[int, int, int]]:
    """Compute (h2h_points, h2h_score_diff, h2h_scores_for) among tied teams only."""
    stats = {
        tid: {"points": 0, "for": 0, "against": 0}
        for tid in tied_teams
    }
    for match in group_matches:
        ta = match["team_a"]
        tb = match["team_b"]
        if ta not in tied_teams or tb not in tied_teams:
            continue
        if ta in disqualified_teams or tb in disqualified_teams:
            continue

        sa = match["score_a"]
        sb = match["score_b"]
        winner = match["winner_id"]
        is_draw = match["is_draw"]

        stats[ta]["for"] += sa
        stats[ta]["against"] += sb
        stats[tb]["for"] += sb
        stats[tb]["against"] += sa

        if is_draw:
            stats[ta]["points"] += draw_points
            stats[tb]["points"] += draw_points
        elif winner == ta:
            stats[ta]["points"] += win_points
            stats[tb]["points"] += loss_points
        elif winner == tb:
            stats[tb]["points"] += win_points
            stats[ta]["points"] += loss_points

    return {
        tid: (
            val["points"],
            val["for"] - val["against"],
            val["for"],
        )
        for tid, val in stats.items()
    }


def _sort_tied_subset(
    rows: list[dict],
    criteria: tuple[str, ...],
    group_matches: list[dict],
    disqualified_teams: set[str],
    *,
    win_points: int,
    draw_points: int,
    loss_points: int,
) -> list[dict]:
    """Recursively sort a list of team standing rows according to tiebreakers."""
    if len(rows) <= 1 or not criteria:
        return sorted(rows, key=lambda r: (r["seed"], r["team_id"]))

    criterion = criteria[0]
    remaining = criteria[1:]

    if criterion == "head_to_head":
        tied_ids = {row["team_id"] for row in rows}
        h2h = _head_to_head_metrics(
            tied_ids,
            group_matches,
            disqualified_teams,
            win_points=win_points,
            draw_points=draw_points,
            loss_points=loss_points,
        )
        key_fn = lambda r: (-h2h[r["team_id"]][0], -h2h[r["team_id"]][1])
    elif criterion == "points":
        key_fn = lambda r: -r["points"]
    elif criterion == "score_diff":
        key_fn = lambda r: -r["score_diff"]
    elif criterion == "scores_for":
        key_fn = lambda r: -r["scores_for"]
    elif criterion == "seed":
        key_fn = lambda r: r["seed"]
    elif criterion == "team_id":
        key_fn = lambda r: r["team_id"]
    else:
        raise ValueError(f"Unsupported tiebreaker criterion: {criterion}")

    buckets: dict[object, list[dict]] = {}
    for row in rows:
        bucket_key = key_fn(row)
        buckets.setdefault(bucket_key, []).append(row)

    ordered: list[dict] = []
    for bucket_key in sorted(buckets.keys()):
        bucket = buckets[bucket_key]
        if len(bucket) == 1:
            ordered.extend(bucket)
        else:
            # If head_to_head split a multi-team tie into a smaller sub-group,
            # re-evaluate remaining criteria (or head_to_head again on smaller subset).
            if criterion == "head_to_head" and len(bucket) < len(rows):
                next_criteria = (criterion,) + remaining
            else:
                next_criteria = remaining
            ordered.extend(
                _sort_tied_subset(
                    bucket,
                    next_criteria,
                    group_matches,
                    disqualified_teams,
                    win_points=win_points,
                    draw_points=draw_points,
                    loss_points=loss_points,
                )
            )
    return ordered


def _atomic_write_raw(
    path: Path,
    fields: list[str],
    rows: list[dict],
    *,
    prefix: str,
) -> None:
    """Atomically write CSV rows via a temporary file in the target directory."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path: str | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            newline="",
            encoding="utf-8",
            dir=path.parent,
            prefix=prefix,
            suffix=".tmp",
            delete=False,
        ) as handle:
            tmp_path = handle.name
            writer = csv.DictWriter(handle, fieldnames=fields)
            writer.writeheader()
            writer.writerows(rows)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_path, path)
    except Exception:
        if tmp_path is not None and os.path.exists(tmp_path):
            os.unlink(tmp_path)
        raise


def _recompute_group_standings(
    group_name: str,
    existing_rows: list[dict],
    group_matches: list[dict],
    *,
    win_points: int,
    draw_points: int,
    loss_points: int,
    qualify_count: int,
    tiebreaker_order: tuple[str, ...],
    updated_at: str | None = None,
) -> list[dict]:
    """Recompute standings for one group from its team rows and match log."""
    disqualified_teams: set[str] = set()
    stats_by_team: dict[str, dict] = {}

    for row in existing_rows:
        tid = row["team_id"]
        disq = bool(row["disqualified"]) or is_cheating_disqualified(tid)
        if disq:
            disqualified_teams.add(tid)
        seed_rec = get_team_seed(tid)
        seed_val = seed_rec["seed"] if seed_rec is not None else row["seed"]
        stats_by_team[tid] = {
            "group_name": group_name,
            "team_id": tid,
            "seed": seed_val,
            "matches_played": 0,
            "wins": 0,
            "losses": 0,
            "draws": 0,
            "points": 0,
            "scores_for": 0,
            "scores_against": 0,
            "score_diff": 0,
            "disqualified": disq,
            "rank": 0,
            "qualified": False,
            "updated_at": updated_at if updated_at is not None else row.get("updated_at", ""),
        }

    for match in group_matches:
        ta = match["team_a"]
        tb = match["team_b"]
        if ta not in stats_by_team or tb not in stats_by_team:
            continue

        ta_disq = ta in disqualified_teams
        tb_disq = tb in disqualified_teams

        if ta_disq and tb_disq:
            # Both disqualified: match voided.
            continue
        if ta_disq:
            # Disqualified team's results are voided; opponent credited win.
            stats_by_team[tb]["matches_played"] += 1
            stats_by_team[tb]["wins"] += 1
            stats_by_team[tb]["points"] += win_points
            if match["score_b"] > match["score_a"]:
                stats_by_team[tb]["scores_for"] += match["score_b"]
                stats_by_team[tb]["scores_against"] += match["score_a"]
            continue
        if tb_disq:
            stats_by_team[ta]["matches_played"] += 1
            stats_by_team[ta]["wins"] += 1
            stats_by_team[ta]["points"] += win_points
            if match["score_a"] > match["score_b"]:
                stats_by_team[ta]["scores_for"] += match["score_a"]
                stats_by_team[ta]["scores_against"] += match["score_b"]
            continue

        sa = match["score_a"]
        sb = match["score_b"]
        stats_by_team[ta]["matches_played"] += 1
        stats_by_team[tb]["matches_played"] += 1
        stats_by_team[ta]["scores_for"] += sa
        stats_by_team[ta]["scores_against"] += sb
        stats_by_team[tb]["scores_for"] += sb
        stats_by_team[tb]["scores_against"] += sa

        if match["is_draw"]:
            stats_by_team[ta]["draws"] += 1
            stats_by_team[tb]["draws"] += 1
            stats_by_team[ta]["points"] += draw_points
            stats_by_team[tb]["points"] += draw_points
        elif match["winner_id"] == ta:
            stats_by_team[ta]["wins"] += 1
            stats_by_team[tb]["losses"] += 1
            stats_by_team[ta]["points"] += win_points
            stats_by_team[tb]["points"] += loss_points
        elif match["winner_id"] == tb:
            stats_by_team[tb]["wins"] += 1
            stats_by_team[ta]["losses"] += 1
            stats_by_team[tb]["points"] += win_points
            stats_by_team[ta]["points"] += loss_points

    for rec in stats_by_team.values():
        rec["score_diff"] = rec["scores_for"] - rec["scores_against"]

    active_rows = [r for r in stats_by_team.values() if not r["disqualified"]]
    disq_rows = [r for r in stats_by_team.values() if r["disqualified"]]

    ordered_active = _sort_tied_subset(
        active_rows,
        tiebreaker_order,
        group_matches,
        disqualified_teams,
        win_points=win_points,
        draw_points=draw_points,
        loss_points=loss_points,
    )
    ordered_disq = sorted(disq_rows, key=lambda r: (r["seed"], r["team_id"]))

    ordered = ordered_active + ordered_disq
    for idx, rec in enumerate(ordered, start=1):
        rec["rank"] = idx
        rec["qualified"] = (not rec["disqualified"]) and (idx <= qualify_count)

    return ordered


def initialize_standings(
    group_name: str | None = None,
    *,
    win_points: int = DEFAULT_WIN_POINTS,
    draw_points: int = DEFAULT_DRAW_POINTS,
    loss_points: int = DEFAULT_LOSS_POINTS,
    qualify_count: int = DEFAULT_QUALIFY_COUNT,
    tiebreaker_order: tuple[str, ...] | list[str] | None = None,
    overwrite: bool = True,
) -> dict[str, list[dict]]:
    """Initialize standings rows for generated groups."""
    _validate_non_negative_int(win_points, "win_points")
    _validate_non_negative_int(draw_points, "draw_points")
    _validate_non_negative_int(loss_points, "loss_points")
    _validate_non_negative_int(qualify_count, "qualify_count")
    tiebreakers = _validate_tiebreaker_order(tiebreaker_order)

    if group_name is not None:
        normalized_group = _normalize_group_name(group_name)
        target_groups = {normalized_group: get_group(normalized_group, include_byes=False)}
    else:
        target_groups = list_groups(include_byes=False)
        if not target_groups:
            raise ValueError("No groups exist; generate groups before initializing standings")

    existing_standings = [
        _normalize_standing_row(r) for r in _read_raw(_standings_path(), STANDINGS_FIELDS)
    ]
    existing_matches = [
        _normalize_match_row(r) for r in _read_raw(_matches_path(), STANDINGS_MATCH_FIELDS)
    ]

    if not overwrite:
        existing_group_names = {r["group_name"] for r in existing_standings}
        overlap = set(target_groups.keys()) & existing_group_names
        if overlap:
            raise ValueError(
                f"Standings already initialized for group(s): {', '.join(sorted(overlap))}"
            )

    # Validate all group teams before writing anything
    timestamp = _now_iso()
    new_group_rows: dict[str, list[dict]] = {}
    for gname, members in target_groups.items():
        if not members:
            raise ValueError(f"Group {gname} has no teams")
        seen_teams: set[str] = set()
        seed_rows: list[dict] = []
        for member in members:
            tid = member["team_id"]
            if tid in seen_teams:
                raise ValueError(f"Duplicate team {tid} in group {gname}")
            seen_teams.add(tid)
            if get_team(tid) is None:
                raise KeyError(f"Team does not exist: {tid}")
            seed_rec = get_team_seed(tid)
            seed_val = seed_rec["seed"] if seed_rec is not None else member["seed"]
            if seed_val is None or seed_val < 1:
                raise ValueError(f"Missing or invalid seed for team {tid}")
            seed_rows.append(
                {
                    "group_name": gname,
                    "team_id": tid,
                    "seed": seed_val,
                    "disqualified": is_cheating_disqualified(tid),
                    "updated_at": timestamp,
                }
            )
        new_group_rows[gname] = _recompute_group_standings(
            gname,
            seed_rows,
            [],
            win_points=win_points,
            draw_points=draw_points,
            loss_points=loss_points,
            qualify_count=qualify_count,
            tiebreaker_order=tiebreakers,
            updated_at=timestamp,
        )

    preserved_standings = [
        r for r in existing_standings if r["group_name"] not in target_groups
    ]
    preserved_matches = [
        m for m in existing_matches if m["group_name"] not in target_groups
    ]

    all_standings = preserved_standings + [
        row for rows in new_group_rows.values() for row in rows
    ]
    all_standings.sort(key=lambda r: (_group_sort_key(r["group_name"]), r["rank"], r["team_id"]))

    _atomic_write_pair(
        [_to_match_csv_row(m) for m in preserved_matches],
        [_to_standing_csv_row(r) for r in all_standings],
    )

    return dict(
        sorted(new_group_rows.items(), key=lambda item: _group_sort_key(item[0]))
    )


def record_group_match_result(
    match_id: str,
    team_a: str,
    team_b: str,
    score_a: int,
    score_b: int,
    *,
    group_name: str | None = None,
    is_forfeit: bool = False,
    forfeit_loser: str | None = None,
    win_points: int = DEFAULT_WIN_POINTS,
    draw_points: int = DEFAULT_DRAW_POINTS,
    loss_points: int = DEFAULT_LOSS_POINTS,
    qualify_count: int = DEFAULT_QUALIFY_COUNT,
    tiebreaker_order: tuple[str, ...] | list[str] | None = None,
) -> dict:
    """Record a group match result and atomically update group standings."""
    if match_id is None or not str(match_id).strip():
        raise ValueError("Match ID is required")
    cleaned_match_id = str(match_id).strip()

    if team_a is None or not str(team_a).strip() or team_b is None or not str(team_b).strip():
        raise ValueError("Both team_a and team_b are required")
    cleaned_a = str(team_a).strip()
    cleaned_b = str(team_b).strip()
    if cleaned_a == cleaned_b:
        raise ValueError("A team cannot play against itself")

    if get_team(cleaned_a) is None:
        raise KeyError(f"Team does not exist: {cleaned_a}")
    if get_team(cleaned_b) is None:
        raise KeyError(f"Team does not exist: {cleaned_b}")

    score_a_val = _validate_non_negative_int(score_a, "score_a")
    score_b_val = _validate_non_negative_int(score_b, "score_b")
    _validate_non_negative_int(win_points, "win_points")
    _validate_non_negative_int(draw_points, "draw_points")
    _validate_non_negative_int(loss_points, "loss_points")
    _validate_non_negative_int(qualify_count, "qualify_count")
    tiebreakers = _validate_tiebreaker_order(tiebreaker_order)

    existing_matches = [
        _normalize_match_row(r) for r in _read_raw(_matches_path(), STANDINGS_MATCH_FIELDS)
    ]
    if any(m["match_id"] == cleaned_match_id for m in existing_matches):
        raise ValueError(f"Duplicate match result for match_id: {cleaned_match_id}")

    standings_rows = [
        _normalize_standing_row(r) for r in _read_raw(_standings_path(), STANDINGS_FIELDS)
    ]
    row_a = next((r for r in standings_rows if r["team_id"] == cleaned_a), None)
    row_b = next((r for r in standings_rows if r["team_id"] == cleaned_b), None)
    if row_a is None or row_b is None:
        raise ValueError("Both teams must have initialized group standings")
    if row_a["group_name"] != row_b["group_name"]:
        raise ValueError(
            f"Teams {cleaned_a} (group {row_a['group_name']}) and "
            f"{cleaned_b} (group {row_b['group_name']}) are in different groups"
        )

    target_group = row_a["group_name"]
    pair = frozenset((cleaned_a, cleaned_b))
    if any(
        m["group_name"] == target_group
        and frozenset((m["team_a"], m["team_b"])) == pair
        for m in existing_matches
    ):
        raise ValueError(
            f"These teams already played their round-robin match in group {target_group}"
        )
    if score_a_val > 2 or score_b_val > 2 or score_a_val + score_b_val != 2:
        raise ValueError(
            "A best-of-2 group result must be 2-0, 1-1, or 0-2"
        )
    if group_name is not None:
        normalized_group = _normalize_group_name(group_name)
        if normalized_group != target_group:
            raise ValueError(
                f"Teams belong to group {target_group}, not {normalized_group}"
            )

    a_disq = row_a["disqualified"] or is_cheating_disqualified(cleaned_a)
    b_disq = row_b["disqualified"] or is_cheating_disqualified(cleaned_b)
    if (a_disq or b_disq) and not is_forfeit:
        raise ValueError(
            "Disqualified team cannot play a normal match; record as forfeit or recalculate standings"
        )

    cleaned_forfeit_loser: str | None = None
    if forfeit_loser is not None:
        cleaned_forfeit_loser = str(forfeit_loser).strip()
        if cleaned_forfeit_loser not in {cleaned_a, cleaned_b}:
            raise ValueError("forfeit_loser must be one of the match teams")
        if not is_forfeit:
            raise ValueError("forfeit_loser requires is_forfeit=True")

    if is_forfeit:
        if cleaned_forfeit_loser is not None:
            if cleaned_forfeit_loser == cleaned_a and score_a_val > score_b_val:
                raise ValueError("forfeit_loser does not match recorded scores")
            if cleaned_forfeit_loser == cleaned_b and score_b_val > score_a_val:
                raise ValueError("forfeit_loser does not match recorded scores")
            winner_id = cleaned_b if cleaned_forfeit_loser == cleaned_a else cleaned_a
        else:
            if score_a_val == score_b_val:
                raise ValueError("Forfeit match with equal scores requires forfeit_loser")
            winner_id = cleaned_a if score_a_val > score_b_val else cleaned_b
        is_draw = False
        forfeiter = (
            cleaned_forfeit_loser
            if cleaned_forfeit_loser is not None
            else (cleaned_b if winner_id == cleaned_a else cleaned_a)
        )
        expected_scores = (
            (0, 2) if forfeiter == cleaned_a else (2, 0)
        )
        if (score_a_val, score_b_val) != expected_scores:
            raise ValueError("A group-stage forfeit must be recorded as 0-2")
    else:
        if score_a_val == score_b_val:
            winner_id = ""
            is_draw = True
        elif score_a_val > score_b_val:
            winner_id = cleaned_a
            is_draw = False
        else:
            winner_id = cleaned_b
            is_draw = False

    match_record = {
        "match_id": cleaned_match_id,
        "group_name": target_group,
        "team_a": cleaned_a,
        "team_b": cleaned_b,
        "score_a": score_a_val,
        "score_b": score_b_val,
        "winner_id": winner_id,
        "is_draw": is_draw,
        "is_forfeit": bool(is_forfeit),
        "recorded_at": _now_iso(),
    }

    updated_matches = existing_matches + [match_record]
    group_rows = [r for r in standings_rows if r["group_name"] == target_group]
    group_matches = [m for m in updated_matches if m["group_name"] == target_group]
    recomputed_group = _recompute_group_standings(
        target_group,
        group_rows,
        group_matches,
        win_points=win_points,
        draw_points=draw_points,
        loss_points=loss_points,
        qualify_count=qualify_count,
        tiebreaker_order=tiebreakers,
        updated_at=_now_iso(),
    )

    other_rows = [r for r in standings_rows if r["group_name"] != target_group]
    all_standings = other_rows + recomputed_group
    all_standings.sort(key=lambda r: (_group_sort_key(r["group_name"]), r["rank"], r["team_id"]))

    _atomic_write_pair(
        [_to_match_csv_row(m) for m in updated_matches],
        [_to_standing_csv_row(r) for r in all_standings],
    )

    return {
        "match": match_record,
        "group_name": target_group,
        "standings": recomputed_group,
    }


def recalculate_standings(
    *,
    win_points: int = DEFAULT_WIN_POINTS,
    draw_points: int = DEFAULT_DRAW_POINTS,
    loss_points: int = DEFAULT_LOSS_POINTS,
    qualify_count: int = DEFAULT_QUALIFY_COUNT,
    tiebreaker_order: tuple[str, ...] | list[str] | None = None,
) -> dict[str, list[dict]]:
    """Recompute and persist all group standings (e.g. after disqualification or rule change)."""
    _validate_non_negative_int(win_points, "win_points")
    _validate_non_negative_int(draw_points, "draw_points")
    _validate_non_negative_int(loss_points, "loss_points")
    _validate_non_negative_int(qualify_count, "qualify_count")
    tiebreakers = _validate_tiebreaker_order(tiebreaker_order)

    standings_rows = [
        _normalize_standing_row(r) for r in _read_raw(_standings_path(), STANDINGS_FIELDS)
    ]
    if not standings_rows:
        return {}

    matches = [
        _normalize_match_row(r) for r in _read_raw(_matches_path(), STANDINGS_MATCH_FIELDS)
    ]

    by_group: dict[str, list[dict]] = {}
    for row in standings_rows:
        by_group.setdefault(row["group_name"], []).append(row)

    recomputed: dict[str, list[dict]] = {}
    all_rows: list[dict] = []
    timestamp = _now_iso()
    for gname in sorted(by_group.keys(), key=_group_sort_key):
        gmatches = [m for m in matches if m["group_name"] == gname]
        g_rows = _recompute_group_standings(
            gname,
            by_group[gname],
            gmatches,
            win_points=win_points,
            draw_points=draw_points,
            loss_points=loss_points,
            qualify_count=qualify_count,
            tiebreaker_order=tiebreakers,
            updated_at=timestamp,
        )
        recomputed[gname] = g_rows
        all_rows.extend(g_rows)

    _atomic_write_raw(
        _standings_path(),
        STANDINGS_FIELDS,
        [_to_standing_csv_row(r) for r in all_rows],
        prefix=".standings_",
    )
    return recomputed


def list_standings(
    *,
    win_points: int = DEFAULT_WIN_POINTS,
    draw_points: int = DEFAULT_DRAW_POINTS,
    loss_points: int = DEFAULT_LOSS_POINTS,
    qualify_count: int = DEFAULT_QUALIFY_COUNT,
    tiebreaker_order: tuple[str, ...] | list[str] | None = None,
) -> dict[str, list[dict]]:
    """Return standings for all groups, reflecting current disqualifications and tiebreakers."""
    _validate_non_negative_int(win_points, "win_points")
    _validate_non_negative_int(draw_points, "draw_points")
    _validate_non_negative_int(loss_points, "loss_points")
    _validate_non_negative_int(qualify_count, "qualify_count")
    tiebreakers = _validate_tiebreaker_order(tiebreaker_order)

    standings_rows = [
        _normalize_standing_row(r) for r in _read_raw(_standings_path(), STANDINGS_FIELDS)
    ]
    if not standings_rows:
        return {}

    matches = [
        _normalize_match_row(r) for r in _read_raw(_matches_path(), STANDINGS_MATCH_FIELDS)
    ]
    by_group: dict[str, list[dict]] = {}
    for row in standings_rows:
        by_group.setdefault(row["group_name"], []).append(row)

    result: dict[str, list[dict]] = {}
    for gname in sorted(by_group.keys(), key=_group_sort_key):
        gmatches = [m for m in matches if m["group_name"] == gname]
        result[gname] = _recompute_group_standings(
            gname,
            by_group[gname],
            gmatches,
            win_points=win_points,
            draw_points=draw_points,
            loss_points=loss_points,
            qualify_count=qualify_count,
            tiebreaker_order=tiebreakers,
        )
    return result


def get_group_standings(
    group_name: str,
    *,
    win_points: int = DEFAULT_WIN_POINTS,
    draw_points: int = DEFAULT_DRAW_POINTS,
    loss_points: int = DEFAULT_LOSS_POINTS,
    qualify_count: int = DEFAULT_QUALIFY_COUNT,
    tiebreaker_order: tuple[str, ...] | list[str] | None = None,
) -> list[dict]:
    """Return ranked standings for a specific group."""
    normalized = _normalize_group_name(group_name)
    all_groups = list_standings(
        win_points=win_points,
        draw_points=draw_points,
        loss_points=loss_points,
        qualify_count=qualify_count,
        tiebreaker_order=tiebreaker_order,
    )
    if normalized not in all_groups:
        raise KeyError(f"Standings do not exist for group: {normalized}")
    return all_groups[normalized]


def get_team_standing(
    team_id: str,
    *,
    qualify_count: int = DEFAULT_QUALIFY_COUNT,
    tiebreaker_order: tuple[str, ...] | list[str] | None = None,
) -> dict | None:
    """Return a single team's standing record, or None if not initialized."""
    if team_id is None or not str(team_id).strip():
        return None
    cleaned = str(team_id).strip()
    all_groups = list_standings(
        qualify_count=qualify_count,
        tiebreaker_order=tiebreaker_order,
    )
    for rows in all_groups.values():
        for row in rows:
            if row["team_id"] == cleaned:
                return row
    return None


def get_qualifiers(
    group_name: str | None = None,
    *,
    qualify_count: int = DEFAULT_QUALIFY_COUNT,
    tiebreaker_order: tuple[str, ...] | list[str] | None = None,
    win_points: int = DEFAULT_WIN_POINTS,
    draw_points: int = DEFAULT_DRAW_POINTS,
    loss_points: int = DEFAULT_LOSS_POINTS,
) -> list[dict]:
    """Return qualifying teams across all groups or within a single group."""
    _validate_non_negative_int(qualify_count, "qualify_count")
    if group_name is not None:
        rows = get_group_standings(
            group_name,
            win_points=win_points,
            draw_points=draw_points,
            loss_points=loss_points,
            qualify_count=qualify_count,
            tiebreaker_order=tiebreaker_order,
        )
        return [row for row in rows if row["qualified"]]

    all_groups = list_standings(
        win_points=win_points,
        draw_points=draw_points,
        loss_points=loss_points,
        qualify_count=qualify_count,
        tiebreaker_order=tiebreaker_order,
    )
    qualifiers: list[dict] = []
    for gname in sorted(all_groups.keys(), key=_group_sort_key):
        qualifiers.extend(row for row in all_groups[gname] if row["qualified"])
    return qualifiers


def get_group_progression() -> dict[str, dict[str, list[dict]]]:
    """Return completed-group placements: top two upper, third lower, rest out."""
    groups = list_standings()
    if not groups:
        raise ValueError("Standings are not initialized")

    from modules.groups import generate_round_robin_pairings

    expected_pairings = generate_round_robin_pairings()
    recorded_matches = [
        match
        for match in (
            _normalize_match_row(row)
            for row in _read_raw(_matches_path(), STANDINGS_MATCH_FIELDS)
        )
    ]
    progression: dict[str, dict[str, list[dict]]] = {}
    for group_name, standings in groups.items():
        expected = {
            frozenset((pairing["team_a"], pairing["team_b"]))
            for pairing in expected_pairings.get(group_name, [])
            if not pairing.get("is_bye")
        }
        actual = {
            frozenset((match["team_a"], match["team_b"]))
            for match in recorded_matches
            if match["group_name"] == group_name
        }
        if actual != expected:
            missing = len(expected - actual)
            raise ValueError(
                f"Group {group_name} is incomplete: {missing} round-robin match(es) remain"
            )
        progression[group_name] = {
            "upper": standings[:2],
            "lower": standings[2:3],
            "eliminated": standings[3:],
        }
    return progression


def list_recorded_group_matches(group_name: str | None = None) -> list[dict]:
    """Return recorded group matches (all or filtered by group)."""
    matches = [
        _normalize_match_row(r) for r in _read_raw(_matches_path(), STANDINGS_MATCH_FIELDS)
    ]
    if group_name is not None:
        normalized = _normalize_group_name(group_name)
        matches = [m for m in matches if m["group_name"] == normalized]
    return matches


def correct_group_match_result(
    match_id: str,
    score_a: int,
    score_b: int,
    *,
    is_forfeit: bool = False,
    forfeit_loser: str | None = None,
    win_points: int = DEFAULT_WIN_POINTS,
    draw_points: int = DEFAULT_DRAW_POINTS,
    loss_points: int = DEFAULT_LOSS_POINTS,
    qualify_count: int = DEFAULT_QUALIFY_COUNT,
    tiebreaker_order: tuple[str, ...] | list[str] | None = None,
) -> dict:
    """Correct a previously recorded group match result and recalculate standings."""
    if match_id is None or not str(match_id).strip():
        raise ValueError("Match ID is required")
    cleaned_mid = str(match_id).strip()
    score_a_val = _validate_non_negative_int(score_a, "score_a")
    score_b_val = _validate_non_negative_int(score_b, "score_b")
    if score_a_val > 2 or score_b_val > 2 or score_a_val + score_b_val != 2:
        raise ValueError(
            "A best-of-2 group result must be 2-0, 1-1, or 0-2"
        )
    _validate_non_negative_int(win_points, "win_points")
    _validate_non_negative_int(draw_points, "draw_points")
    _validate_non_negative_int(loss_points, "loss_points")
    _validate_non_negative_int(qualify_count, "qualify_count")
    tiebreakers = _validate_tiebreaker_order(tiebreaker_order)

    existing_matches = [
        _normalize_match_row(r) for r in _read_raw(_matches_path(), STANDINGS_MATCH_FIELDS)
    ]
    target_match = next((m for m in existing_matches if m["match_id"] == cleaned_mid), None)
    if target_match is None:
        raise KeyError(f"Recorded group match does not exist: {cleaned_mid}")

    ta = target_match["team_a"]
    tb = target_match["team_b"]
    target_group = target_match["group_name"]

    if forfeit_loser is not None:
        cleaned_loser = str(forfeit_loser).strip()
        if cleaned_loser not in {ta, tb}:
            raise ValueError("forfeit_loser must be one of the match teams")
        if not is_forfeit:
            raise ValueError("forfeit_loser requires is_forfeit=True")
    else:
        cleaned_loser = None

    if is_forfeit:
        if cleaned_loser is not None:
            if cleaned_loser == ta and score_a_val > score_b_val:
                raise ValueError("forfeit_loser does not match recorded scores")
            if cleaned_loser == tb and score_b_val > score_a_val:
                raise ValueError("forfeit_loser does not match recorded scores")
            winner_id = tb if cleaned_loser == ta else ta
        else:
            if score_a_val == score_b_val:
                raise ValueError("Forfeit match with equal scores requires forfeit_loser")
            winner_id = ta if score_a_val > score_b_val else tb
        expected_scores = (0, 2) if winner_id == tb else (2, 0)
        if (score_a_val, score_b_val) != expected_scores:
            raise ValueError("A group-stage forfeit must be recorded as 0-2")
        is_draw = False
    else:
        if score_a_val == score_b_val:
            winner_id = ""
            is_draw = True
        elif score_a_val > score_b_val:
            winner_id = ta
            is_draw = False
        else:
            winner_id = tb
            is_draw = False

    updated_record = {
        "match_id": cleaned_mid,
        "group_name": target_group,
        "team_a": ta,
        "team_b": tb,
        "score_a": score_a_val,
        "score_b": score_b_val,
        "winner_id": winner_id,
        "is_draw": is_draw,
        "is_forfeit": bool(is_forfeit),
        "recorded_at": _now_iso(),
    }

    updated_matches = [
        updated_record if m["match_id"] == cleaned_mid else m for m in existing_matches
    ]
    standings_rows = [
        _normalize_standing_row(r) for r in _read_raw(_standings_path(), STANDINGS_FIELDS)
    ]
    group_rows = [r for r in standings_rows if r["group_name"] == target_group]
    group_matches = [m for m in updated_matches if m["group_name"] == target_group]
    recomputed_group = _recompute_group_standings(
        target_group,
        group_rows,
        group_matches,
        win_points=win_points,
        draw_points=draw_points,
        loss_points=loss_points,
        qualify_count=qualify_count,
        tiebreaker_order=tiebreakers,
        updated_at=_now_iso(),
    )

    other_rows = [r for r in standings_rows if r["group_name"] != target_group]
    all_standings = other_rows + recomputed_group
    all_standings.sort(key=lambda r: (_group_sort_key(r["group_name"]), r["rank"], r["team_id"]))

    _atomic_write_pair(
        [_to_match_csv_row(m) for m in updated_matches],
        [_to_standing_csv_row(r) for r in all_standings],
    )
    return {
        "match": updated_record,
        "group_name": target_group,
        "standings": recomputed_group,
    }


def clear_standings() -> None:
    """Remove all persisted standings and standings match history."""
    _atomic_write_pair([], [])
