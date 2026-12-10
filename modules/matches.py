import csv
from datetime import datetime, timezone
import os
from pathlib import Path
import tempfile

from config import MATCHES_CSV
from modules.bracket import (
    BYE_SLOT,
    get_bracket_match,
    record_bracket_match_result,
)
from modules.eligibility import check_team_eligibility
from modules.groups import _normalize_group_name, get_team_group
from modules.penalties import is_cheating_disqualified
from modules.registration import get_team
from modules.standings import (
    DEFAULT_DRAW_POINTS,
    DEFAULT_LOSS_POINTS,
    DEFAULT_QUALIFY_COUNT,
    DEFAULT_WIN_POINTS,
    get_team_standing,
    list_recorded_group_matches,
    record_group_match_result,
)


VALID_STAGES = {"group", "bracket", "standalone"}
VALID_RESULT_TYPES = {"normal", "forfeit", "walkover"}
FINALIZED_STATUSES = {"completed", "forfeited", "walkover"}
VALID_MATCH_STATUSES = FINALIZED_STATUSES | {"scheduled", "cancelled"}

MATCH_FIELDS = [
    "match_id",
    "stage",
    "group_name",
    "bracket",
    "team_a",
    "team_b",
    "score_a",
    "score_b",
    "winner_id",
    "loser_id",
    "is_draw",
    "result_type",
    "forfeit_loser",
    "status",
    "notes",
    "created_at",
    "updated_at",
]


def _ensure_file(path: Path) -> None:
    """Create the matches CSV file with headers if it does not exist."""
    path.parent.mkdir(parents=True, exist_ok=True)
    if not path.exists():
        with path.open("w", newline="", encoding="utf-8") as handle:
            csv.DictWriter(handle, fieldnames=MATCH_FIELDS).writeheader()


def _read_raw(path: Path) -> list[dict]:
    """Read raw match CSV rows."""
    _ensure_file(path)
    with path.open("r", newline="", encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def _atomic_write_raw(path: Path, rows: list[dict]) -> None:
    """Atomically write match rows via a temporary file and os.replace."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path: str | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            newline="",
            encoding="utf-8",
            dir=path.parent,
            prefix=".matches_",
            suffix=".tmp",
            delete=False,
        ) as handle:
            tmp_path = handle.name
            writer = csv.DictWriter(handle, fieldnames=MATCH_FIELDS)
            writer.writeheader()
            writer.writerows(rows)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_path, path)
    except Exception:
        if tmp_path is not None and os.path.exists(tmp_path):
            os.unlink(tmp_path)
        raise


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _normalize_row(row: dict) -> dict:
    """Convert a raw CSV match row into a typed dictionary."""
    return {
        "match_id": row["match_id"],
        "stage": row["stage"],
        "group_name": row.get("group_name", ""),
        "bracket": row.get("bracket", ""),
        "team_a": row["team_a"],
        "team_b": row["team_b"],
        "score_a": int(row["score_a"]) if row.get("score_a", "") not in ("", None) else None,
        "score_b": int(row["score_b"]) if row.get("score_b", "") not in ("", None) else None,
        "winner_id": row.get("winner_id", ""),
        "loser_id": row.get("loser_id", ""),
        "is_draw": str(row.get("is_draw", "false")).lower() == "true",
        "result_type": row.get("result_type", ""),
        "forfeit_loser": row.get("forfeit_loser", ""),
        "status": row["status"],
        "notes": row.get("notes", ""),
        "created_at": row.get("created_at", ""),
        "updated_at": row.get("updated_at", ""),
    }


def _to_csv_row(rec: dict) -> dict:
    """Serialize a typed match record into CSV strings."""
    return {
        "match_id": str(rec["match_id"]),
        "stage": str(rec["stage"]),
        "group_name": str(rec.get("group_name", "")),
        "bracket": str(rec.get("bracket", "")),
        "team_a": str(rec["team_a"]),
        "team_b": str(rec["team_b"]),
        "score_a": "" if rec.get("score_a") is None else str(rec["score_a"]),
        "score_b": "" if rec.get("score_b") is None else str(rec["score_b"]),
        "winner_id": str(rec.get("winner_id", "")),
        "loser_id": str(rec.get("loser_id", "")),
        "is_draw": "true" if rec.get("is_draw") else "false",
        "result_type": str(rec.get("result_type", "")),
        "forfeit_loser": str(rec.get("forfeit_loser", "")),
        "status": str(rec["status"]),
        "notes": str(rec.get("notes", "")),
        "created_at": str(rec.get("created_at", "")),
        "updated_at": str(rec.get("updated_at", "")),
    }


def _validate_match_id(match_id: str) -> str:
    if match_id is None or not str(match_id).strip():
        raise ValueError("Match ID is required")
    return str(match_id).strip()


def _validate_team_pair(team_a: str, team_b: str) -> tuple[str, str]:
    if team_a is None or not str(team_a).strip():
        raise ValueError("team_a is required")
    if team_b is None or not str(team_b).strip():
        raise ValueError("team_b is required")
    cleaned_a = str(team_a).strip()
    cleaned_b = str(team_b).strip()
    if cleaned_a == BYE_SLOT or cleaned_b == BYE_SLOT:
        raise ValueError("Cannot record a played match against a BYE slot")
    if cleaned_a == cleaned_b:
        raise ValueError("A team cannot play against itself")
    if get_team(cleaned_a) is None:
        raise KeyError(f"Team does not exist: {cleaned_a}")
    if get_team(cleaned_b) is None:
        raise KeyError(f"Team does not exist: {cleaned_b}")
    return cleaned_a, cleaned_b


def _validate_non_negative_int(value: int, field_name: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ValueError(f"{field_name} must be a non-negative integer")
    return value


def _try_get_bracket_match(match_id: str) -> dict | None:
    try:
        return get_bracket_match(match_id)
    except KeyError:
        return None


def _resolve_group_context(
    cleaned_a: str,
    cleaned_b: str,
    group_name: str | None,
) -> str:
    """Resolve and validate group membership for a group-stage match."""
    standing_a = get_team_standing(cleaned_a)
    standing_b = get_team_standing(cleaned_b)
    if standing_a is not None and standing_b is not None:
        grp_a = standing_a["group_name"]
        grp_b = standing_b["group_name"]
    else:
        grp_rec_a = get_team_group(cleaned_a)
        grp_rec_b = get_team_group(cleaned_b)
        if grp_rec_a is None or grp_rec_b is None:
            raise ValueError("Both teams must belong to initialized groups for a group match")
        grp_a = grp_rec_a["group_name"]
        grp_b = grp_rec_b["group_name"]

    if grp_a != grp_b:
        raise ValueError(
            f"Teams {cleaned_a} (group {grp_a}) and {cleaned_b} (group {grp_b}) are in different groups"
        )
    if group_name is not None:
        normalized = _normalize_group_name(group_name)
        if normalized != grp_a:
            raise ValueError(f"Teams belong to group {grp_a}, not {normalized}")
    return grp_a


def create_match(
    match_id: str,
    team_a: str,
    team_b: str,
    *,
    stage: str = "group",
    group_name: str | None = None,
    notes: str = "",
) -> dict:
    """Create a scheduled match record after validating teams and stage context."""
    cleaned_mid = _validate_match_id(match_id)
    cleaned_a, cleaned_b = _validate_team_pair(team_a, team_b)
    cleaned_stage = str(stage).strip().lower()
    if cleaned_stage not in VALID_STAGES:
        raise ValueError(f"Invalid match stage '{stage}'; expected one of {sorted(VALID_STAGES)}")

    rows = [_normalize_row(r) for r in _read_raw(MATCHES_CSV)]
    if any(r["match_id"] == cleaned_mid for r in rows):
        raise ValueError(f"Match ID already exists: {cleaned_mid}")

    resolved_group = ""
    resolved_bracket = ""
    if cleaned_stage == "group":
        resolved_group = _resolve_group_context(cleaned_a, cleaned_b, group_name)
    elif cleaned_stage == "bracket":
        b_match = get_bracket_match(cleaned_mid)
        if b_match["status"] != "ready":
            raise ValueError(
                f"Bracket match {cleaned_mid} is not ready to be scheduled"
            )
        if {b_match["team_a"], b_match["team_b"]} != {cleaned_a, cleaned_b}:
            raise ValueError(
                f"Teams ({cleaned_a}, {cleaned_b}) do not match bracket match "
                f"{cleaned_mid} ({b_match['team_a']}, {b_match['team_b']})"
            )
        resolved_bracket = b_match["bracket"]
    elif group_name is not None:
        resolved_group = _normalize_group_name(group_name)

    unable_to_play = {}
    for tid in (cleaned_a, cleaned_b):
        disqualified = is_cheating_disqualified(tid)
        locked_ineligible = False
        if not disqualified:
            team = get_team(tid) or {}
            locked = str(team.get("roster_locked", "false")).lower() == "true"
            if locked:
                locked_ineligible = not check_team_eligibility(
                    tid, auto_forfeit=False
                )["eligible"]
        if disqualified or locked_ineligible:
            unable_to_play[tid] = (
                "cheating disqualification" if disqualified
                else "fewer than five eligible players"
            )
    if len(unable_to_play) == 2:
        raise ValueError(
            "Cannot automatically award a match when both teams are unable to play"
        )

    timestamp = _now_iso()
    record = {
        "match_id": cleaned_mid,
        "stage": cleaned_stage,
        "group_name": resolved_group,
        "bracket": resolved_bracket,
        "team_a": cleaned_a,
        "team_b": cleaned_b,
        "score_a": None,
        "score_b": None,
        "winner_id": "",
        "loser_id": "",
        "is_draw": False,
        "result_type": "",
        "forfeit_loser": "",
        "status": "scheduled",
        "notes": str(notes).strip(),
        "created_at": timestamp,
        "updated_at": timestamp,
    }
    rows.append(record)
    _atomic_write_raw(MATCHES_CSV, [_to_csv_row(r) for r in rows])
    if unable_to_play:
        forfeiting_team = next(iter(unable_to_play))
        record_forfeit(
            cleaned_mid,
            forfeiting_team,
            stage=cleaned_stage,
            group_name=resolved_group or None,
            notes=f"Automatic forfeit: {unable_to_play[forfeiting_team]}",
        )
        return get_match(cleaned_mid)
    return record


def _snapshot_paths(paths: list[Path]) -> dict[Path, bytes | None]:
    return {p: (p.read_bytes() if p.exists() else None) for p in paths}


def _restore_paths(snapshots: dict[Path, bytes | None]) -> None:
    for path, content in snapshots.items():
        if content is None:
            if path.exists():
                path.unlink()
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(content)


def record_match_result(
    match_id: str,
    team_a: str | None = None,
    team_b: str | None = None,
    score_a: int = 0,
    score_b: int = 0,
    *,
    stage: str | None = None,
    group_name: str | None = None,
    result_type: str = "normal",
    forfeit_loser: str | None = None,
    require_eligible: bool = False,
    final_lan: bool = False,
    notes: str = "",
    win_points: int = DEFAULT_WIN_POINTS,
    draw_points: int = DEFAULT_DRAW_POINTS,
    loss_points: int = DEFAULT_LOSS_POINTS,
    qualify_count: int = DEFAULT_QUALIFY_COUNT,
) -> dict:
    """Validate and record a match result, forfeit, or walkover, updating standings or bracket."""
    cleaned_mid = _validate_match_id(match_id)
    cleaned_type = str(result_type).strip().lower()
    if cleaned_type not in VALID_RESULT_TYPES:
        raise ValueError(
            f"Invalid result_type '{result_type}'; expected one of {sorted(VALID_RESULT_TYPES)}"
        )

    score_a_val = _validate_non_negative_int(score_a, "score_a")
    score_b_val = _validate_non_negative_int(score_b, "score_b")

    rows = [_normalize_row(r) for r in _read_raw(MATCHES_CSV)]
    existing = next((r for r in rows if r["match_id"] == cleaned_mid), None)

    if existing is not None:
        if existing["status"] in FINALIZED_STATUSES:
            raise ValueError(
                f"Duplicate or conflicting result: match {cleaned_mid} is already '{existing['status']}'"
            )
        if existing["status"] == "cancelled":
            raise ValueError(f"Match {cleaned_mid} is cancelled and cannot record a result")
        resolved_stage = existing["stage"]
        if stage is not None and str(stage).strip().lower() != resolved_stage:
            raise ValueError(
                f"Conflicting stage for match {cleaned_mid}: expected '{resolved_stage}'"
            )
        if team_a is not None and str(team_a).strip() != existing["team_a"]:
            raise ValueError(
                f"Conflicting team_a for match {cleaned_mid}: expected '{existing['team_a']}'"
            )
        if team_b is not None and str(team_b).strip() != existing["team_b"]:
            raise ValueError(
                f"Conflicting team_b for match {cleaned_mid}: expected '{existing['team_b']}'"
            )
        cleaned_a = existing["team_a"]
        cleaned_b = existing["team_b"]
        if group_name is not None and existing["group_name"]:
            if _normalize_group_name(group_name) != existing["group_name"]:
                raise ValueError(
                    f"Conflicting group_name for match {cleaned_mid}: expected '{existing['group_name']}'"
                )
    else:
        bracket_lookup = _try_get_bracket_match(cleaned_mid)
        if stage is None:
            resolved_stage = "bracket" if bracket_lookup is not None else "group"
        else:
            resolved_stage = str(stage).strip().lower()
            if resolved_stage not in VALID_STAGES:
                raise ValueError(
                    f"Invalid match stage '{stage}'; expected one of {sorted(VALID_STAGES)}"
                )

        if resolved_stage == "bracket":
            if bracket_lookup is None:
                raise KeyError(f"Bracket match does not exist: {cleaned_mid}")
            if team_a is None:
                team_a = bracket_lookup["team_a"]
            if team_b is None:
                team_b = bracket_lookup["team_b"]
            if (str(team_a).strip(), str(team_b).strip()) != (
                bracket_lookup["team_a"],
                bracket_lookup["team_b"],
            ):
                raise ValueError(
                    f"Teams do not match bracket match {cleaned_mid} "
                    f"({bracket_lookup['team_a']} vs {bracket_lookup['team_b']})"
                )
        cleaned_a, cleaned_b = _validate_team_pair(team_a, team_b)

    # Check subsystem conflicts before updating anything
    resolved_group = ""
    resolved_bracket = ""
    if resolved_stage == "group":
        resolved_group = _resolve_group_context(
            cleaned_a,
            cleaned_b,
            group_name or (existing["group_name"] if existing else None),
        )
        if any(m["match_id"] == cleaned_mid for m in list_recorded_group_matches(resolved_group)):
            raise ValueError(
                f"Duplicate or conflicting result: match {cleaned_mid} is already recorded in standings"
            )
    elif resolved_stage == "bracket":
        b_match = get_bracket_match(cleaned_mid)
        if b_match["status"] != "ready":
            raise ValueError(
                f"Bracket match {cleaned_mid} cannot be recorded (status: '{b_match['status']}')"
            )
        resolved_bracket = b_match["bracket"]

    is_forfeit_flag = cleaned_type in {"forfeit", "walkover"}
    cleaned_forfeit_loser: str | None = None
    if forfeit_loser is not None:
        cleaned_forfeit_loser = str(forfeit_loser).strip()
        if cleaned_forfeit_loser not in {cleaned_a, cleaned_b}:
            raise ValueError("forfeit_loser must be one of the match teams")
        if not is_forfeit_flag:
            raise ValueError("forfeit_loser requires result_type='forfeit' or 'walkover'")

    # Enforce cheating disqualification and optional roster eligibility rules
    a_disq = is_cheating_disqualified(cleaned_a)
    b_disq = is_cheating_disqualified(cleaned_b)
    if a_disq and b_disq:
        raise ValueError("Both teams are disqualified; neither team can win or advance")

    a_inelig_reason: str | None = None
    b_inelig_reason: str | None = None
    if require_eligible:
        elig_a = check_team_eligibility(
            cleaned_a, final_lan=final_lan, auto_forfeit=False
        )
        elig_b = check_team_eligibility(
            cleaned_b, final_lan=final_lan, auto_forfeit=False
        )
        if not elig_a["eligible"]:
            a_inelig_reason = elig_a["reason"]
        if not elig_b["eligible"]:
            b_inelig_reason = elig_b["reason"]
        if a_inelig_reason and b_inelig_reason:
            raise ValueError("Both teams fail roster eligibility requirements")

    if not is_forfeit_flag:
        if a_disq or b_disq:
            disq_team = cleaned_a if a_disq else cleaned_b
            raise ValueError(
                f"Disqualified team {disq_team} cannot win or play a normal match; record as forfeit or walkover"
            )
        if a_inelig_reason or b_inelig_reason:
            inelig_team = cleaned_a if a_inelig_reason else cleaned_b
            reason = a_inelig_reason or b_inelig_reason
            raise ValueError(
                f"Ineligible team {inelig_team} must forfeit: {reason}"
            )
        if resolved_stage == "bracket" and score_a_val == score_b_val:
            raise ValueError("Bracket matches cannot end in a tie")
        if score_a_val == score_b_val:
            winner_id = ""
            loser_id = ""
            is_draw = True
        elif score_a_val > score_b_val:
            winner_id = cleaned_a
            loser_id = cleaned_b
            is_draw = False
        else:
            winner_id = cleaned_b
            loser_id = cleaned_a
            is_draw = False
        final_status = "completed"
    else:
        # Forfeit / walkover resolution
        if cleaned_forfeit_loser is None:
            if a_disq and not b_disq:
                cleaned_forfeit_loser = cleaned_a
            elif b_disq and not a_disq:
                cleaned_forfeit_loser = cleaned_b
            elif a_inelig_reason and not b_inelig_reason:
                cleaned_forfeit_loser = cleaned_a
            elif b_inelig_reason and not a_inelig_reason:
                cleaned_forfeit_loser = cleaned_b
            elif score_a_val > score_b_val:
                cleaned_forfeit_loser = cleaned_b
            elif score_b_val > score_a_val:
                cleaned_forfeit_loser = cleaned_a
            else:
                raise ValueError(
                    "Forfeit or walkover with equal scores requires forfeit_loser"
                )

        if cleaned_forfeit_loser == cleaned_a and score_a_val > score_b_val:
            raise ValueError("forfeit_loser does not match recorded scores")
        if cleaned_forfeit_loser == cleaned_b and score_b_val > score_a_val:
            raise ValueError("forfeit_loser does not match recorded scores")

        loser_id = cleaned_forfeit_loser
        winner_id = cleaned_b if loser_id == cleaned_a else cleaned_a
        is_draw = False

        if is_cheating_disqualified(winner_id):
            raise ValueError(f"Disqualified team {winner_id} cannot win a match")
        if require_eligible and not check_team_eligibility(winner_id, final_lan=final_lan)["eligible"]:
            raise ValueError(f"Ineligible team {winner_id} cannot win a forfeit or walkover")

        final_status = "forfeited" if cleaned_type == "forfeit" else "walkover"

    # Delegate to downstream subsystem and rollback on local CSV write failure
    downstream_result: dict | None = None
    if resolved_stage == "group":
        from modules.standings import _matches_path, _standings_path

        snapshots = _snapshot_paths([_matches_path(), _standings_path()])
        try:
            downstream_result = record_group_match_result(
                cleaned_mid,
                cleaned_a,
                cleaned_b,
                score_a_val,
                score_b_val,
                group_name=resolved_group,
                is_forfeit=is_forfeit_flag,
                forfeit_loser=cleaned_forfeit_loser if is_forfeit_flag else None,
                win_points=win_points,
                draw_points=draw_points,
                loss_points=loss_points,
                qualify_count=qualify_count,
            )
        except Exception:
            _restore_paths(snapshots)
            raise
    elif resolved_stage == "bracket":
        import modules.bracket as bracket_mod

        snapshots = _snapshot_paths([bracket_mod.BRACKET_CSV])
        try:
            downstream_result = record_bracket_match_result(
                cleaned_mid,
                score_a_val,
                score_b_val,
                is_forfeit=is_forfeit_flag,
                forfeit_loser=cleaned_forfeit_loser if is_forfeit_flag else None,
            )
        except Exception:
            _restore_paths(snapshots)
            raise
    else:
        snapshots = {}

    timestamp = _now_iso()
    record = {
        "match_id": cleaned_mid,
        "stage": resolved_stage,
        "group_name": resolved_group,
        "bracket": resolved_bracket,
        "team_a": cleaned_a,
        "team_b": cleaned_b,
        "score_a": score_a_val,
        "score_b": score_b_val,
        "winner_id": winner_id,
        "loser_id": loser_id,
        "is_draw": is_draw,
        "result_type": cleaned_type,
        "forfeit_loser": cleaned_forfeit_loser or "",
        "status": final_status,
        "notes": str(notes).strip() if notes else (existing["notes"] if existing else ""),
        "created_at": existing["created_at"] if existing else timestamp,
        "updated_at": timestamp,
    }

    updated_rows = [r for r in rows if r["match_id"] != cleaned_mid] + [record]
    try:
        _atomic_write_raw(MATCHES_CSV, [_to_csv_row(r) for r in updated_rows])
    except Exception:
        if snapshots:
            _restore_paths(snapshots)
        raise

    return {
        "match": record,
        "downstream": downstream_result,
    }


def record_forfeit(
    match_id: str,
    forfeiting_team_id: str,
    *,
    team_a: str | None = None,
    team_b: str | None = None,
    score_winner: int = 2,
    score_loser: int = 0,
    stage: str | None = None,
    group_name: str | None = None,
    require_eligible: bool = False,
    final_lan: bool = False,
    notes: str = "",
    win_points: int = DEFAULT_WIN_POINTS,
    draw_points: int = DEFAULT_DRAW_POINTS,
    loss_points: int = DEFAULT_LOSS_POINTS,
    qualify_count: int = DEFAULT_QUALIFY_COUNT,
) -> dict:
    """Record a match forfeit against forfeiting_team_id and award the win to opponent."""
    cleaned_mid = _validate_match_id(match_id)
    if forfeiting_team_id is None or not str(forfeiting_team_id).strip():
        raise ValueError("forfeiting_team_id is required")
    cleaned_forfeiter = str(forfeiting_team_id).strip()
    sw = _validate_non_negative_int(score_winner, "score_winner")
    sl = _validate_non_negative_int(score_loser, "score_loser")
    if sw < sl:
        raise ValueError("score_winner cannot be less than score_loser")

    ta, tb = _resolve_participants_for_helper(cleaned_mid, team_a, team_b, stage)
    if cleaned_forfeiter not in {ta, tb}:
        raise ValueError(
            f"Forfeiting team {cleaned_forfeiter} is not a participant in match {cleaned_mid}"
        )

    score_a = sl if cleaned_forfeiter == ta else sw
    score_b = sl if cleaned_forfeiter == tb else sw
    return record_match_result(
        cleaned_mid,
        ta,
        tb,
        score_a,
        score_b,
        stage=stage,
        group_name=group_name,
        result_type="forfeit",
        forfeit_loser=cleaned_forfeiter,
        require_eligible=require_eligible,
        final_lan=final_lan,
        notes=notes,
        win_points=win_points,
        draw_points=draw_points,
        loss_points=loss_points,
        qualify_count=qualify_count,
    )


def record_walkover(
    match_id: str,
    winner_id: str,
    *,
    team_a: str | None = None,
    team_b: str | None = None,
    score_winner: int = 2,
    score_loser: int = 0,
    stage: str | None = None,
    group_name: str | None = None,
    require_eligible: bool = False,
    final_lan: bool = False,
    notes: str = "",
    win_points: int = DEFAULT_WIN_POINTS,
    draw_points: int = DEFAULT_DRAW_POINTS,
    loss_points: int = DEFAULT_LOSS_POINTS,
    qualify_count: int = DEFAULT_QUALIFY_COUNT,
) -> dict:
    """Record a walkover win for winner_id."""
    cleaned_mid = _validate_match_id(match_id)
    if winner_id is None or not str(winner_id).strip():
        raise ValueError("winner_id is required")
    cleaned_winner = str(winner_id).strip()
    sw = _validate_non_negative_int(score_winner, "score_winner")
    sl = _validate_non_negative_int(score_loser, "score_loser")
    if sw < sl:
        raise ValueError("score_winner cannot be less than score_loser")

    ta, tb = _resolve_participants_for_helper(cleaned_mid, team_a, team_b, stage)
    if cleaned_winner not in {ta, tb}:
        raise ValueError(
            f"Winner {cleaned_winner} is not a participant in match {cleaned_mid}"
        )

    loser = tb if cleaned_winner == ta else ta
    score_a = sw if cleaned_winner == ta else sl
    score_b = sw if cleaned_winner == tb else sl
    return record_match_result(
        cleaned_mid,
        ta,
        tb,
        score_a,
        score_b,
        stage=stage,
        group_name=group_name,
        result_type="walkover",
        forfeit_loser=loser,
        require_eligible=require_eligible,
        final_lan=final_lan,
        notes=notes,
        win_points=win_points,
        draw_points=draw_points,
        loss_points=loss_points,
        qualify_count=qualify_count,
    )


def forfeit_remaining_matches(team_id: str) -> list[dict]:
    """Award known scheduled matches to opponents of an ineligible roster."""
    cleaned_team_id = str(team_id).strip()
    forfeits = []
    for match in list_matches(status="scheduled", team_id=cleaned_team_id):
        forfeits.append(
            record_forfeit(
                match["match_id"],
                cleaned_team_id,
                stage=match["stage"],
                group_name=match.get("group_name") or None,
                score_winner=2,
                score_loser=0,
                notes="Automatic forfeit: team has fewer than 5 eligible players",
            )
        )

    from modules.bracket import (
        list_bracket_matches,
        record_bracket_match_result,
    )

    for match in list_bracket_matches(status="ready"):
        if cleaned_team_id not in {match["team_a"], match["team_b"]}:
            continue
        winner = (
            match["team_b"] if match["team_a"] == cleaned_team_id
            else match["team_a"]
        )
        score_a, score_b = (
            (0, 2) if match["team_a"] == cleaned_team_id else (2, 0)
        )
        forfeits.append(
            record_bracket_match_result(
                match["match_id"],
                score_a,
                score_b,
                is_forfeit=True,
                forfeit_loser=cleaned_team_id,
            )
        )
    return forfeits


def _resolve_participants_for_helper(
    match_id: str,
    team_a: str | None,
    team_b: str | None,
    stage: str | None,
) -> tuple[str, str]:
    existing = next(
        (_normalize_row(r) for r in _read_raw(MATCHES_CSV) if r["match_id"] == match_id),
        None,
    )
    if existing is not None:
        return (
            existing["team_a"] if team_a is None else str(team_a).strip(),
            existing["team_b"] if team_b is None else str(team_b).strip(),
        )
    if stage == "bracket" or (stage is None and _try_get_bracket_match(match_id) is not None):
        b_match = get_bracket_match(match_id)
        return (
            b_match["team_a"] if team_a is None else str(team_a).strip(),
            b_match["team_b"] if team_b is None else str(team_b).strip(),
        )
    if team_a is None or team_b is None:
        raise ValueError("team_a and team_b are required for a new non-bracket match")
    return str(team_a).strip(), str(team_b).strip()


def get_match(match_id: str) -> dict:
    """Return a match record from matches.csv (or raise KeyError if not found)."""
    cleaned_mid = _validate_match_id(match_id)
    for row in _read_raw(MATCHES_CSV):
        if row["match_id"] == cleaned_mid:
            return _normalize_row(row)
    raise KeyError(f"Match does not exist: {cleaned_mid}")


def list_matches(
    *,
    stage: str | None = None,
    status: str | None = None,
    team_id: str | None = None,
    group_name: str | None = None,
) -> list[dict]:
    """Return match records filtered optionally by stage, status, team, or group."""
    rows = [_normalize_row(r) for r in _read_raw(MATCHES_CSV)]
    if stage is not None:
        cleaned_stage = str(stage).strip().lower()
        if cleaned_stage not in VALID_STAGES:
            raise ValueError(f"Invalid stage filter: {stage}")
        rows = [r for r in rows if r["stage"] == cleaned_stage]
    if status is not None:
        cleaned_status = str(status).strip().lower()
        if cleaned_status not in VALID_MATCH_STATUSES:
            raise ValueError(f"Invalid status filter: {status}")
        rows = [r for r in rows if r["status"] == cleaned_status]
    if team_id is not None:
        cleaned_tid = str(team_id).strip()
        rows = [r for r in rows if cleaned_tid in {r["team_a"], r["team_b"]}]
    if group_name is not None:
        cleaned_grp = _normalize_group_name(group_name)
        rows = [r for r in rows if r["group_name"] == cleaned_grp]
    return rows


def update_match_status(
    match_id: str,
    status: str,
    *,
    notes: str | None = None,
) -> dict:
    """Update status for non-finalized matches (e.g., scheduled <-> cancelled)."""
    cleaned_mid = _validate_match_id(match_id)
    cleaned_status = str(status).strip().lower()
    if cleaned_status not in VALID_MATCH_STATUSES:
        raise ValueError(f"Invalid match status: {status}")

    rows = [_normalize_row(r) for r in _read_raw(MATCHES_CSV)]
    target = next((r for r in rows if r["match_id"] == cleaned_mid), None)
    if target is None:
        raise KeyError(f"Match does not exist: {cleaned_mid}")
    if target["status"] in FINALIZED_STATUSES and cleaned_status != target["status"]:
        raise ValueError(
            f"Cannot change status of finalized match {cleaned_mid} ({target['status']})"
        )

    target["status"] = cleaned_status
    if notes is not None:
        target["notes"] = str(notes).strip()
    target["updated_at"] = _now_iso()
    _atomic_write_raw(MATCHES_CSV, [_to_csv_row(r) for r in rows])
    return target


def validate_match_record(match_id: str) -> dict:
    """Validate a persisted match record's integrity and subsystem consistency."""
    match = get_match(match_id)
    errors: list[str] = []

    if get_team(match["team_a"]) is None:
        errors.append(f"Unregistered team_a: {match['team_a']}")
    if get_team(match["team_b"]) is None:
        errors.append(f"Unregistered team_b: {match['team_b']}")
    if match["team_a"] == match["team_b"]:
        errors.append("team_a and team_b cannot be the same")

    if match["status"] in FINALIZED_STATUSES:
        if match["score_a"] is None or match["score_b"] is None:
            errors.append("Finalized match is missing scores")
        elif match["score_a"] < 0 or match["score_b"] < 0:
            errors.append("Match scores cannot be negative")
        if match["winner_id"] and is_cheating_disqualified(match["winner_id"]):
            errors.append(f"Disqualified team {match['winner_id']} recorded as winner")
        if not match["is_draw"] and match["winner_id"] not in {match["team_a"], match["team_b"]}:
            errors.append("Non-draw finalized match is missing valid winner_id")

    return {
        "valid": len(errors) == 0,
        "match_id": match["match_id"],
        "status": match["status"],
        "errors": errors,
    }


def clear_matches() -> None:
    """Remove all match records from matches.csv."""
    _atomic_write_raw(MATCHES_CSV, [])
