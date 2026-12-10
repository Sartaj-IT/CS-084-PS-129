import csv
from datetime import datetime, timezone
import math
import os
from pathlib import Path
import tempfile

from config import BRACKET_CSV
from modules.eligibility import check_team_eligibility
from modules.penalties import is_cheating_disqualified
from modules.registration import get_team
from modules.seeding import get_team_seed
from modules.standings import get_group_progression, list_standings


BYE_SLOT = "BYE"
VALID_BRACKETS = {"upper", "lower", "grand_final"}
VALID_STATUSES = {
    "pending",
    "ready",
    "completed",
    "bye",
    "conditional",
    "not_required",
    "blocked",
}
ACTIVE_STATUSES = {"pending", "ready"}

BRACKET_FIELDS = [
    "match_id",
    "bracket",
    "round_number",
    "match_number",
    "team_a",
    "team_b",
    "seed_a",
    "seed_b",
    "score_a",
    "score_b",
    "winner_id",
    "loser_id",
    "status",
    "winner_next_match_id",
    "winner_next_slot",
    "loser_next_match_id",
    "loser_next_slot",
    "is_forfeit",
    "updated_at",
]


def _ensure_file(path: Path) -> None:
    """Create the brackets CSV file with headers if it does not exist."""
    path.parent.mkdir(parents=True, exist_ok=True)
    if not path.exists():
        with path.open("w", newline="", encoding="utf-8") as handle:
            csv.DictWriter(handle, fieldnames=BRACKET_FIELDS).writeheader()


def _read_raw(path: Path) -> list[dict]:
    """Read raw bracket CSV rows."""
    _ensure_file(path)
    with path.open("r", newline="", encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def _atomic_write_raw(path: Path, rows: list[dict]) -> None:
    """Atomically write bracket rows via a temporary file and os.replace."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path: str | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            newline="",
            encoding="utf-8",
            dir=path.parent,
            prefix=".brackets_",
            suffix=".tmp",
            delete=False,
        ) as handle:
            tmp_path = handle.name
            writer = csv.DictWriter(handle, fieldnames=BRACKET_FIELDS)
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
    """Convert a CSV bracket row into a typed dictionary."""
    return {
        "match_id": row["match_id"],
        "bracket": row["bracket"],
        "round_number": int(row["round_number"]),
        "match_number": int(row["match_number"]),
        "team_a": row.get("team_a", ""),
        "team_b": row.get("team_b", ""),
        "seed_a": int(row["seed_a"]) if row.get("seed_a", "") not in ("", None) else None,
        "seed_b": int(row["seed_b"]) if row.get("seed_b", "") not in ("", None) else None,
        "score_a": int(row["score_a"]) if row.get("score_a", "") not in ("", None) else None,
        "score_b": int(row["score_b"]) if row.get("score_b", "") not in ("", None) else None,
        "winner_id": row.get("winner_id", ""),
        "loser_id": row.get("loser_id", ""),
        "status": row["status"],
        "winner_next_match_id": row.get("winner_next_match_id", ""),
        "winner_next_slot": row.get("winner_next_slot", ""),
        "loser_next_match_id": row.get("loser_next_match_id", ""),
        "loser_next_slot": row.get("loser_next_slot", ""),
        "is_forfeit": str(row.get("is_forfeit", "false")).lower() == "true",
        "updated_at": row.get("updated_at", ""),
    }


def _to_csv_row(rec: dict) -> dict:
    """Serialize a typed bracket match dict to CSV strings."""
    return {
        "match_id": str(rec["match_id"]),
        "bracket": str(rec["bracket"]),
        "round_number": str(rec["round_number"]),
        "match_number": str(rec["match_number"]),
        "team_a": str(rec.get("team_a", "")),
        "team_b": str(rec.get("team_b", "")),
        "seed_a": "" if rec.get("seed_a") is None else str(rec["seed_a"]),
        "seed_b": "" if rec.get("seed_b") is None else str(rec["seed_b"]),
        "score_a": "" if rec.get("score_a") is None else str(rec["score_a"]),
        "score_b": "" if rec.get("score_b") is None else str(rec["score_b"]),
        "winner_id": str(rec.get("winner_id", "")),
        "loser_id": str(rec.get("loser_id", "")),
        "status": str(rec["status"]),
        "winner_next_match_id": str(rec.get("winner_next_match_id", "")),
        "winner_next_slot": str(rec.get("winner_next_slot", "")),
        "loser_next_match_id": str(rec.get("loser_next_match_id", "")),
        "loser_next_slot": str(rec.get("loser_next_slot", "")),
        "is_forfeit": "true" if rec.get("is_forfeit") else "false",
        "updated_at": str(rec.get("updated_at", "")),
    }


def _seed_order(bracket_size: int) -> list[int]:
    """Generate standard tournament seed placement order for a power-of-two bracket."""
    order = [1, 2]
    size = 2
    while size < bracket_size:
        next_sum = size * 2 + 1
        expanded: list[int] = []
        for seed in order:
            expanded.extend([seed, next_sum - seed])
        order = expanded
        size *= 2
    return order


def _validate_and_collect_participants(
    team_ids: list[str] | None,
    *,
    qualify_count: int,
    use_standings: bool,
    require_eligible: bool,
    final_lan: bool,
) -> list[tuple[str, int]]:
    """Collect and deterministically order (team_id, bracket_seed) pairs."""
    if team_ids is not None:
        if not isinstance(team_ids, (list, tuple)):
            raise ValueError("team_ids must be a list or tuple of team IDs")
        seen: set[str] = set()
        entries: list[tuple[str, int, str]] = []
        for raw_tid in team_ids:
            if raw_tid is None or not str(raw_tid).strip():
                raise ValueError("Team ID cannot be blank")
            cleaned = str(raw_tid).strip()
            if cleaned == BYE_SLOT:
                raise ValueError(f"'{BYE_SLOT}' is reserved for bracket byes")
            if cleaned in seen:
                raise ValueError(f"Duplicate team ID in bracket participants: {cleaned}")
            seen.add(cleaned)
            if get_team(cleaned) is None:
                raise KeyError(f"Team does not exist: {cleaned}")
            if is_cheating_disqualified(cleaned):
                raise ValueError(f"Disqualified team cannot enter bracket: {cleaned}")
            if require_eligible:
                elig = check_team_eligibility(cleaned, final_lan=final_lan)
                if not elig["eligible"]:
                    raise ValueError(
                        f"Team {cleaned} is not eligible for bracket: {elig['reason']}"
                    )
            seed_rec = get_team_seed(cleaned)
            if seed_rec is None:
                raise ValueError(f"Team {cleaned} does not have a seed")
            entries.append((cleaned, seed_rec["seed"], cleaned))

        entries.sort(key=lambda item: (item[1], item[2]))
        participants = [(tid, seed) for tid, seed, _ in entries]
    elif use_standings:
        if qualify_count != 2:
            raise ValueError(
                "BR-03 bracket progression requires exactly the top 2 teams per group"
            )
        progression = get_group_progression()
        standings = list_standings(qualify_count=qualify_count)
        if not standings:
            raise ValueError(
                "No group standings found; initialize standings or pass team_ids"
            )
        qualifiers = [
            row
            for group_result in progression.values()
            for row in group_result["upper"]
        ]
        if len(qualifiers) < 2:
            raise ValueError("At least 2 qualified teams are required to generate a bracket")

        seen = set()
        # Rank group winners ahead of runners-up, then by group performance & seed.
        qualifiers_sorted = sorted(
            qualifiers,
            key=lambda q: (
                q["rank"],
                -q["points"],
                -q["score_diff"],
                -q["scores_for"],
                q["seed"],
                q["team_id"],
            ),
        )
        participants = []
        for idx, q in enumerate(qualifiers_sorted, start=1):
            tid = q["team_id"]
            if tid == BYE_SLOT:
                raise ValueError(f"'{BYE_SLOT}' is reserved for bracket byes")
            if tid in seen:
                raise ValueError(f"Duplicate qualified team: {tid}")
            seen.add(tid)
            if get_team(tid) is None:
                raise KeyError(f"Team does not exist: {tid}")
            if is_cheating_disqualified(tid):
                raise ValueError(f"Disqualified team cannot enter bracket: {tid}")
            if require_eligible:
                elig = check_team_eligibility(tid, final_lan=final_lan)
                if not elig["eligible"]:
                    raise ValueError(
                        f"Team {tid} is not eligible for bracket: {elig['reason']}"
                    )
            seed_rec = get_team_seed(tid)
            seed_val = seed_rec["seed"] if seed_rec is not None else idx
            participants.append((tid, seed_val))
    else:
        from modules.seeding import list_seeds

        seeded = list_seeds()
        if len(seeded) < 2:
            raise ValueError("At least 2 seeded teams are required to generate a bracket")
        participants = []
        for rec in seeded:
            tid = rec["team_id"]
            if tid == BYE_SLOT:
                raise ValueError(f"'{BYE_SLOT}' is reserved for bracket byes")
            if get_team(tid) is None:
                raise KeyError(f"Team does not exist: {tid}")
            if is_cheating_disqualified(tid):
                raise ValueError(f"Disqualified team cannot enter bracket: {tid}")
            if require_eligible:
                elig = check_team_eligibility(tid, final_lan=final_lan)
                if not elig["eligible"]:
                    raise ValueError(
                        f"Team {tid} is not eligible for bracket: {elig['reason']}"
                    )
            participants.append((tid, rec["seed"]))

    if len(participants) < 2:
        raise ValueError("At least 2 teams are required to generate a double-elimination bracket")
    return participants


def _make_match(
    match_id: str,
    bracket: str,
    round_number: int,
    match_number: int,
    *,
    status: str = "pending",
    winner_next_match_id: str = "",
    winner_next_slot: str = "",
    loser_next_match_id: str = "",
    loser_next_slot: str = "",
    timestamp: str = "",
) -> dict:
    return {
        "match_id": match_id,
        "bracket": bracket,
        "round_number": round_number,
        "match_number": match_number,
        "team_a": "",
        "team_b": "",
        "seed_a": None,
        "seed_b": None,
        "score_a": None,
        "score_b": None,
        "winner_id": "",
        "loser_id": "",
        "status": status,
        "winner_next_match_id": winner_next_match_id,
        "winner_next_slot": winner_next_slot,
        "loser_next_match_id": loser_next_match_id,
        "loser_next_slot": loser_next_slot,
        "is_forfeit": False,
        "updated_at": timestamp,
    }


def _place_team_into_slot(
    matches_by_id: dict[str, dict],
    target_match_id: str,
    target_slot: str,
    team_id: str,
    seed: int | None,
    timestamp: str,
) -> None:
    """Place a team (or BYE_SLOT) into a downstream match slot without duplicates."""
    if not target_match_id:
        return
    target = matches_by_id.get(target_match_id)
    if target is None:
        raise ValueError(f"Broken bracket link: missing target match {target_match_id}")

    if target_slot == "a":
        existing = target["team_a"]
        if existing and existing != team_id:
            raise ValueError(
                f"Slot A of {target_match_id} already occupied by {existing}"
            )
        target["team_a"] = team_id
        target["seed_a"] = None if team_id == BYE_SLOT else seed
    elif target_slot == "b":
        existing = target["team_b"]
        if existing and existing != team_id:
            raise ValueError(
                f"Slot B of {target_match_id} already occupied by {existing}"
            )
        target["team_b"] = team_id
        target["seed_b"] = None if team_id == BYE_SLOT else seed
    else:
        raise ValueError(f"Invalid target slot '{target_slot}' for {target_match_id}")

    if team_id != BYE_SLOT and target["team_a"] == target["team_b"] == team_id:
        raise ValueError(f"Team {team_id} cannot face itself in {target_match_id}")
    target["updated_at"] = timestamp


def _propagate_byes_and_readiness(
    matches_by_id: dict[str, dict],
    seed_lookup: dict[str, int | None],
    timestamp: str,
) -> None:
    """Resolve bye matches and mark fully populated matches as ready."""
    changed = True
    while changed:
        changed = False
        for match in matches_by_id.values():
            if match["status"] != "pending":
                continue
            ta = match["team_a"]
            tb = match["team_b"]
            if not ta or not tb:
                continue

            if ta == BYE_SLOT and tb == BYE_SLOT:
                match["status"] = "bye"
                match["winner_id"] = BYE_SLOT
                match["loser_id"] = BYE_SLOT
                match["updated_at"] = timestamp
                _place_team_into_slot(
                    matches_by_id,
                    match["winner_next_match_id"],
                    match["winner_next_slot"],
                    BYE_SLOT,
                    None,
                    timestamp,
                )
                _place_team_into_slot(
                    matches_by_id,
                    match["loser_next_match_id"],
                    match["loser_next_slot"],
                    BYE_SLOT,
                    None,
                    timestamp,
                )
                changed = True
            elif ta == BYE_SLOT or tb == BYE_SLOT:
                winner = tb if ta == BYE_SLOT else ta
                winner_seed = match["seed_b"] if ta == BYE_SLOT else match["seed_a"]
                if winner_seed is None:
                    winner_seed = seed_lookup.get(winner)
                match["status"] = "bye"
                match["winner_id"] = winner
                match["loser_id"] = BYE_SLOT
                match["updated_at"] = timestamp
                _place_team_into_slot(
                    matches_by_id,
                    match["winner_next_match_id"],
                    match["winner_next_slot"],
                    winner,
                    winner_seed,
                    timestamp,
                )
                _place_team_into_slot(
                    matches_by_id,
                    match["loser_next_match_id"],
                    match["loser_next_slot"],
                    BYE_SLOT,
                    None,
                    timestamp,
                )
                changed = True
            else:
                match["status"] = "ready"
                match["updated_at"] = timestamp
                unavailable = {}
                for team_id in (ta, tb):
                    if not team_id or team_id == BYE_SLOT:
                        continue
                    if is_cheating_disqualified(team_id):
                        unavailable[team_id] = True
                        continue
                    team = get_team(team_id) or {}
                    if str(team.get("roster_locked", "false")).lower() == "true":
                        eligibility = check_team_eligibility(
                            team_id, auto_forfeit=False
                        )
                        if not eligibility["eligible"]:
                            unavailable[team_id] = True
                if len(unavailable) == 1:
                    forfeiting_team = next(iter(unavailable))
                    winner_id = tb if forfeiting_team == ta else ta
                    match["status"] = "completed"
                    match["winner_id"] = winner_id
                    match["loser_id"] = forfeiting_team
                    match["is_forfeit"] = True
                    match["score_a"] = 0 if forfeiting_team == ta else 2
                    match["score_b"] = 0 if forfeiting_team == tb else 2
                    match["updated_at"] = timestamp
                    winner_seed = (
                        match["seed_b"] if winner_id == tb else match["seed_a"]
                    )
                    _place_team_into_slot(
                        matches_by_id,
                        match["winner_next_match_id"],
                        match["winner_next_slot"],
                        winner_id,
                        winner_seed,
                        timestamp,
                    )
                    _place_team_into_slot(
                        matches_by_id,
                        match["loser_next_match_id"],
                        match["loser_next_slot"],
                        BYE_SLOT,
                        None,
                        timestamp,
                    )
                elif len(unavailable) == 2:
                    match["status"] = "blocked"
                    match["updated_at"] = timestamp
                changed = True


def _build_double_elimination_matches(
    participants: list[tuple[str, int]],
) -> list[dict]:
    """Construct complete Upper, Lower, Grand Final, and Reset Final matches."""
    num_teams = len(participants)
    bracket_size = 2 ** math.ceil(math.log2(num_teams))
    k = int(math.log2(bracket_size))
    timestamp = _now_iso()

    matches: list[dict] = []

    # 1. Upper Bracket rounds 1..k
    for ub_r in range(1, k + 1):
        round_matches = bracket_size // (2 ** ub_r)
        for m_idx in range(1, round_matches + 1):
            mid = f"UB-R{ub_r}-M{m_idx}"
            if ub_r < k:
                w_next = f"UB-R{ub_r + 1}-M{(m_idx + 1) // 2}"
                w_slot = "a" if m_idx % 2 == 1 else "b"
            else:
                w_next = "GF1"
                w_slot = "a"

            if k == 1:
                l_next = "GF1"
                l_slot = "b"
            elif ub_r == 1:
                l_next = f"LB-R1-M{(m_idx + 1) // 2}"
                l_slot = "a" if m_idx % 2 == 1 else "b"
            else:
                lb_r = 2 * (ub_r - 1)
                # Reverse order across bracket halves to prevent immediate rematches.
                target_m = round_matches + 1 - m_idx
                l_next = f"LB-R{lb_r}-M{target_m}"
                l_slot = "a"

            matches.append(
                _make_match(
                    mid,
                    "upper",
                    ub_r,
                    m_idx,
                    status="pending",
                    winner_next_match_id=w_next,
                    winner_next_slot=w_slot,
                    loser_next_match_id=l_next,
                    loser_next_slot=l_slot,
                    timestamp=timestamp,
                )
            )

    # 2. Lower Bracket rounds 1..2*(k-1) (when k >= 2)
    if k >= 2:
        total_lb_rounds = 2 * (k - 1)
        for lb_r in range(1, total_lb_rounds + 1):
            exp = (lb_r + 1) // 2 + 1
            round_matches = bracket_size // (2 ** exp)
            for m_idx in range(1, round_matches + 1):
                mid = f"LB-R{lb_r}-M{m_idx}"
                if lb_r == total_lb_rounds:
                    w_next = "GF1"
                    w_slot = "b"
                elif lb_r % 2 == 1:
                    w_next = f"LB-R{lb_r + 1}-M{m_idx}"
                    w_slot = "b"
                else:
                    w_next = f"LB-R{lb_r + 1}-M{(m_idx + 1) // 2}"
                    w_slot = "a" if m_idx % 2 == 1 else "b"

                matches.append(
                    _make_match(
                        mid,
                        "lower",
                        lb_r,
                        m_idx,
                        status="pending",
                        winner_next_match_id=w_next,
                        winner_next_slot=w_slot,
                        loser_next_match_id="",
                        loser_next_slot="",
                        timestamp=timestamp,
                    )
                )

    # 3. Grand Final (GF1) and conditional Reset Final (GF2)
    matches.append(
        _make_match(
            "GF1",
            "grand_final",
            1,
            1,
            status="pending",
            winner_next_match_id="",
            winner_next_slot="",
            loser_next_match_id="",
            loser_next_slot="",
            timestamp=timestamp,
        )
    )
    matches.append(
        _make_match(
            "GF2",
            "grand_final",
            2,
            1,
            status="conditional",
            winner_next_match_id="",
            winner_next_slot="",
            loser_next_match_id="",
            loser_next_slot="",
            timestamp=timestamp,
        )
    )

    matches_by_id = {m["match_id"]: m for m in matches}

    # Place initial seeded participants into UB Round 1 using standard seed pairings.
    seed_order = _seed_order(bracket_size)
    seed_lookup: dict[str, int | None] = {}
    slot_entries: list[tuple[str, int | None]] = []
    for bracket_pos in seed_order:
        if bracket_pos <= num_teams:
            tid, seed_val = participants[bracket_pos - 1]
            slot_entries.append((tid, seed_val))
            seed_lookup[tid] = seed_val
        else:
            slot_entries.append((BYE_SLOT, None))

    ub_r1_count = bracket_size // 2
    for m_idx in range(1, ub_r1_count + 1):
        match = matches_by_id[f"UB-R1-M{m_idx}"]
        tid_a, seed_a = slot_entries[2 * (m_idx - 1)]
        tid_b, seed_b = slot_entries[2 * (m_idx - 1) + 1]
        match["team_a"] = tid_a
        match["seed_a"] = seed_a
        match["team_b"] = tid_b
        match["seed_b"] = seed_b

    _propagate_byes_and_readiness(matches_by_id, seed_lookup, timestamp)
    _validate_match_list(matches)
    return matches


def _compute_team_statuses(matches: list[dict]) -> dict[str, dict]:
    """Derive per-team wins, losses, elimination status, and active match from bracket rows."""
    statuses: dict[str, dict] = {}
    for match in matches:
        for slot_key, seed_key in (("team_a", "seed_a"), ("team_b", "seed_b")):
            tid = match[slot_key]
            if not tid or tid == BYE_SLOT:
                continue
            if tid not in statuses:
                statuses[tid] = {
                    "team_id": tid,
                    "seed": match[seed_key],
                    "wins": 0,
                    "losses": 0,
                    "eliminated": False,
                    "champion": False,
                    "active_match_id": None,
                    "bracket_location": match["bracket"],
                }
            elif statuses[tid]["seed"] is None and match[seed_key] is not None:
                statuses[tid]["seed"] = match[seed_key]

    for match in matches:
        if match["status"] in ACTIVE_STATUSES:
            for slot_key in ("team_a", "team_b"):
                tid = match[slot_key]
                if tid and tid != BYE_SLOT and tid in statuses:
                    statuses[tid]["active_match_id"] = match["match_id"]
                    statuses[tid]["bracket_location"] = match["bracket"]

        if match["status"] == "completed":
            winner = match["winner_id"]
            loser = match["loser_id"]
            if winner and winner != BYE_SLOT and winner in statuses:
                statuses[winner]["wins"] += 1
            if loser and loser != BYE_SLOT and loser in statuses:
                statuses[loser]["losses"] += 1
                if match["bracket"] == "lower" or match["match_id"] == "GF2":
                    statuses[loser]["eliminated"] = True
                    statuses[loser]["bracket_location"] = "eliminated"
                elif match["match_id"] == "GF1":
                    statuses[loser]["eliminated"] = True
                    statuses[loser]["bracket_location"] = "eliminated"

    champion_id, _ = _get_champion_and_runner_up(matches)
    if champion_id and champion_id in statuses:
        statuses[champion_id]["champion"] = True
        statuses[champion_id]["bracket_location"] = "champion"
        statuses[champion_id]["active_match_id"] = None

    return statuses


def _get_champion_and_runner_up(matches: list[dict]) -> tuple[str | None, str | None]:
    """Return (champion_id, runner_up_id) if the tournament has concluded."""
    by_id = {m["match_id"]: m for m in matches}
    gf1 = by_id.get("GF1")
    if gf1 is None or gf1["status"] != "completed":
        return (None, None)
    return (gf1["winner_id"], gf1["loser_id"])


def _grand_final_winner(team_a: str, team_b: str,
                        score_a: int, score_b: int) -> str:
    """Resolve the BO5 final with the upper-bracket finalist starting 1-0."""
    for score, label in ((score_a, "score_a"), (score_b, "score_b")):
        if isinstance(score, bool) or not isinstance(score, int) or score < 0:
            raise ValueError(f"{label} must be a non-negative integer")
    if score_a > 2 or score_b > 3 or score_a + score_b > 4:
        raise ValueError("Grand Final scores exceed the BO5 map limit")

    upper_effective_score = score_a + 1
    lower_effective_score = score_b
    if upper_effective_score >= 3 and lower_effective_score < 3:
        return team_a
    if lower_effective_score >= 3 and upper_effective_score < 3:
        return team_b
    raise ValueError(
        "Grand Final scores must show a completed BO5 after the upper finalist's 1-map advantage"
    )


def _validate_match_list(matches: list[dict]) -> list[str]:
    """Validate structural integrity of bracket matches and raise on serious invariant violations."""
    errors: list[str] = []
    seen_ids: set[str] = set()
    active_teams: dict[str, str] = {}

    for match in matches:
        mid = match["match_id"]
        if not mid:
            errors.append("Blank match_id in bracket")
        elif mid in seen_ids:
            errors.append(f"Duplicate match_id in bracket: {mid}")
        seen_ids.add(mid)

        if match["bracket"] not in VALID_BRACKETS:
            errors.append(f"Invalid bracket '{match['bracket']}' in {mid}")
        if match["status"] not in VALID_STATUSES:
            errors.append(f"Invalid status '{match['status']}' in {mid}")

        ta = match["team_a"]
        tb = match["team_b"]
        if ta and tb and ta != BYE_SLOT and ta == tb:
            errors.append(f"Team {ta} appears on both sides of {mid}")

        for tid in (ta, tb):
            if tid and tid != BYE_SLOT:
                if get_team(tid) is None:
                    errors.append(f"Unregistered team {tid} in match {mid}")
                if match["status"] in ACTIVE_STATUSES:
                    if tid in active_teams:
                        errors.append(
                            f"Team {tid} appears in multiple active matches: "
                            f"{active_teams[tid]} and {mid}"
                        )
                    active_teams[tid] = mid

    if errors:
        raise ValueError("; ".join(errors))
    return errors


def _format_bracket_summary(matches: list[dict]) -> dict:
    """Build structured bracket response from match rows."""
    team_statuses = _compute_team_statuses(matches)
    champion, runner_up = _get_champion_and_runner_up(matches)
    eliminated = sorted(
        tid for tid, st in team_statuses.items() if st["eliminated"]
    )
    return {
        "matches": matches,
        "upper": [m for m in matches if m["bracket"] == "upper"],
        "lower": [m for m in matches if m["bracket"] == "lower"],
        "grand_final": [m for m in matches if m["bracket"] == "grand_final"],
        "champion": champion,
        "runner_up": runner_up,
        "complete": champion is not None,
        "eliminated_teams": eliminated,
        "team_statuses": team_statuses,
    }


def generate_bracket(
    team_ids: list[str] | None = None,
    *,
    qualify_count: int = 2,
    use_standings: bool = True,
    require_eligible: bool = False,
    final_lan: bool = False,
) -> dict:
    """Generate and persist a complete double-elimination bracket."""
    if isinstance(qualify_count, bool) or not isinstance(qualify_count, int) or qualify_count < 1:
        raise ValueError("qualify_count must be a positive integer (>= 1)")

    participants = _validate_and_collect_participants(
        team_ids,
        qualify_count=qualify_count,
        use_standings=use_standings,
        require_eligible=require_eligible,
        final_lan=final_lan,
    )
    matches = _build_double_elimination_matches(participants)
    _atomic_write_raw(BRACKET_CSV, [_to_csv_row(m) for m in matches])
    summary = _format_bracket_summary(matches)
    if use_standings and team_ids is None:
        progression = get_group_progression()
        summary["group_progression"] = progression
        summary["lower_entrants_unrouted"] = [
            row
            for result in progression.values()
            for row in result["lower"]
        ]
        summary["group_eliminated"] = [
            row
            for result in progression.values()
            for row in result["eliminated"]
        ]
    return summary


def get_bracket() -> dict:
    """Retrieve the persisted double-elimination bracket and team statuses."""
    rows = [_normalize_row(r) for r in _read_raw(BRACKET_CSV)]
    return _format_bracket_summary(rows)


def list_bracket_matches(
    *,
    bracket: str | None = None,
    status: str | None = None,
) -> list[dict]:
    """List persisted bracket matches filtered optionally by bracket or status."""
    rows = [_normalize_row(r) for r in _read_raw(BRACKET_CSV)]
    if bracket is not None:
        cleaned_b = str(bracket).strip().lower()
        if cleaned_b not in VALID_BRACKETS:
            raise ValueError(f"Invalid bracket filter: {bracket}")
        rows = [r for r in rows if r["bracket"] == cleaned_b]
    if status is not None:
        cleaned_s = str(status).strip().lower()
        if cleaned_s not in VALID_STATUSES:
            raise ValueError(f"Invalid status filter: {status}")
        rows = [r for r in rows if r["status"] == cleaned_s]
    return rows


def get_bracket_match(match_id: str) -> dict:
    """Retrieve a single bracket match by match_id."""
    if match_id is None or not str(match_id).strip():
        raise ValueError("Match ID is required")
    cleaned = str(match_id).strip()
    for row in _read_raw(BRACKET_CSV):
        if row["match_id"] == cleaned:
            return _normalize_row(row)
    raise KeyError(f"Bracket match does not exist: {cleaned}")


def get_team_elimination_status(team_id: str) -> dict:
    """Return elimination and bracket status for a specific team."""
    if team_id is None or not str(team_id).strip():
        raise ValueError("Team ID is required")
    cleaned = str(team_id).strip()
    if get_team(cleaned) is None:
        raise KeyError(f"Team does not exist: {cleaned}")
    rows = [_normalize_row(r) for r in _read_raw(BRACKET_CSV)]
    statuses = _compute_team_statuses(rows)
    if cleaned not in statuses:
        raise KeyError(f"Team {cleaned} is not in the current bracket")
    return statuses[cleaned]


def advance_bracket_match(
    match_id: str,
    winner_id: str,
    *,
    score_a: int | None = None,
    score_b: int | None = None,
    is_forfeit: bool = False,
) -> dict:
    """Record a match winner in the bracket and advance winner and loser atomically."""
    if match_id is None or not str(match_id).strip():
        raise ValueError("Match ID is required")
    if winner_id is None or not str(winner_id).strip():
        raise ValueError("Winner team ID is required")

    cleaned_mid = str(match_id).strip()
    cleaned_winner = str(winner_id).strip()

    if get_team(cleaned_winner) is None:
        raise KeyError(f"Winner team does not exist: {cleaned_winner}")

    rows = [_normalize_row(r) for r in _read_raw(BRACKET_CSV)]
    if not rows:
        raise ValueError("No bracket has been generated")

    matches_by_id = {r["match_id"]: r for r in rows}
    match = matches_by_id.get(cleaned_mid)
    if match is None:
        raise KeyError(f"Bracket match does not exist: {cleaned_mid}")

    if match["status"] in {"completed", "bye", "not_required"}:
        raise ValueError(
            f"Match {cleaned_mid} is already finalized with status '{match['status']}'"
        )
    if match["status"] != "ready":
        raise ValueError(
            f"Match {cleaned_mid} is not ready to be played (status: '{match['status']}')"
        )
    from modules.disputes import ensure_match_not_blocked

    ensure_match_not_blocked(cleaned_mid)

    ta = match["team_a"]
    tb = match["team_b"]
    if not ta or not tb or ta == BYE_SLOT or tb == BYE_SLOT:
        raise ValueError(f"Match {cleaned_mid} does not have two real teams assigned")
    if cleaned_winner not in {ta, tb}:
        raise ValueError(
            f"Winner {cleaned_winner} is not a participant in match {cleaned_mid} ({ta} vs {tb})"
        )

    if (score_a is None) != (score_b is None):
        raise ValueError("Both score_a and score_b must be provided together")
    if score_a is None:
        raise ValueError("Map scores are required for every bracket match")
    if score_a is not None and score_b is not None:
        for val, label in ((score_a, "score_a"), (score_b, "score_b")):
            if isinstance(val, bool) or not isinstance(val, int) or val < 0:
                raise ValueError(f"{label} must be a non-negative integer")
        if not is_forfeit:
            if score_a == score_b:
                raise ValueError("Bracket match cannot end in a tie unless forfeited")
            expected_winner = (
                _grand_final_winner(ta, tb, score_a, score_b)
                if cleaned_mid == "GF1"
                else (ta if score_a > score_b else tb)
            )
            if expected_winner != cleaned_winner:
                raise ValueError("Winner does not match provided scores")
            if match["bracket"] in {"upper", "lower"} and (
                max(score_a, score_b) != 2 or min(score_a, score_b) > 1
            ):
                raise ValueError(
                    "Upper and lower bracket matches must finish 2-0 or 2-1"
                )
        else:
            if match["bracket"] in {"upper", "lower"}:
                if max(score_a, score_b) != 2 or min(score_a, score_b) > 1:
                    raise ValueError(
                        "Upper and lower bracket forfeits must be recorded as 2-0 or 2-1"
                    )
                if cleaned_winner == ta and score_a != 2:
                    raise ValueError("Forfeit winner must have the winning BO3 score")
                if cleaned_winner == tb and score_b != 2:
                    raise ValueError("Forfeit winner must have the winning BO3 score")
            elif cleaned_winner == ta and score_a <= score_b:
                raise ValueError("Forfeit winner must have the higher score")
            elif cleaned_winner == tb and score_b <= score_a:
                raise ValueError("Forfeit winner must have the higher score")
        match["score_a"] = score_a
        match["score_b"] = score_b

    loser_id = tb if cleaned_winner == ta else ta
    winner_seed = match["seed_a"] if cleaned_winner == ta else match["seed_b"]
    loser_seed = match["seed_b"] if cleaned_winner == ta else match["seed_a"]

    timestamp = _now_iso()
    match["winner_id"] = cleaned_winner
    match["loser_id"] = loser_id
    match["status"] = "completed"
    match["is_forfeit"] = bool(is_forfeit)
    match["updated_at"] = timestamp

    seed_lookup = {
        tid: st["seed"] for tid, st in _compute_team_statuses(rows).items()
    }

    if cleaned_mid == "GF1":
        gf2 = matches_by_id.get("GF2")
        if gf2 is not None:
            gf2["status"] = "not_required"
            gf2["updated_at"] = timestamp
    else:
        _place_team_into_slot(
            matches_by_id,
            match["winner_next_match_id"],
            match["winner_next_slot"],
            cleaned_winner,
            winner_seed,
            timestamp,
        )
        _place_team_into_slot(
            matches_by_id,
            match["loser_next_match_id"],
            match["loser_next_slot"],
            loser_id,
            loser_seed,
            timestamp,
        )
        _propagate_byes_and_readiness(matches_by_id, seed_lookup, timestamp)

    _validate_match_list(rows)
    _atomic_write_raw(BRACKET_CSV, [_to_csv_row(m) for m in rows])
    return {
        "match": match,
        "bracket": _format_bracket_summary(rows),
    }


def record_bracket_match_result(
    match_id: str,
    score_a: int,
    score_b: int,
    *,
    is_forfeit: bool = False,
    forfeit_loser: str | None = None,
) -> dict:
    """Resolve winner from scores/forfeit and advance the bracket match."""
    for val, label in ((score_a, "score_a"), (score_b, "score_b")):
        if isinstance(val, bool) or not isinstance(val, int) or val < 0:
            raise ValueError(f"{label} must be a non-negative integer")

    match = get_bracket_match(match_id)
    ta = match["team_a"]
    tb = match["team_b"]
    if not ta or not tb or ta == BYE_SLOT or tb == BYE_SLOT:
        raise ValueError(f"Match {match_id} is not ready with two real teams")

    if is_forfeit:
        if forfeit_loser is not None:
            cleaned_loser = str(forfeit_loser).strip()
            if cleaned_loser not in {ta, tb}:
                raise ValueError("forfeit_loser must be one of the match teams")
            winner_id = tb if cleaned_loser == ta else ta
        else:
            if score_a == score_b:
                raise ValueError("Forfeit match with equal scores requires forfeit_loser")
            winner_id = ta if score_a > score_b else tb
    else:
        if forfeit_loser is not None:
            raise ValueError("forfeit_loser requires is_forfeit=True")
        if str(match_id) == "GF1":
            winner_id = _grand_final_winner(ta, tb, score_a, score_b)
        else:
            if score_a == score_b:
                raise ValueError("Bracket matches cannot end in a tie")
            if max(score_a, score_b) != 2 or min(score_a, score_b) > 1:
                raise ValueError(
                    "Upper and lower bracket matches must finish 2-0 or 2-1"
                )
            winner_id = ta if score_a > score_b else tb

    return advance_bracket_match(
        match_id,
        winner_id,
        score_a=score_a,
        score_b=score_b,
        is_forfeit=is_forfeit,
    )


def validate_bracket() -> dict:
    """Validate persisted bracket consistency, team IDs, and active match uniqueness."""
    rows = [_normalize_row(r) for r in _read_raw(BRACKET_CSV)]
    if not rows:
        return {"valid": False, "match_count": 0, "errors": ["No bracket generated"]}

    errors: list[str] = []
    seen_ids: set[str] = set()
    active_teams: dict[str, str] = {}
    matches_by_id = {r["match_id"]: r for r in rows}

    for match in rows:
        mid = match["match_id"]
        if not mid:
            errors.append("Blank match_id in bracket")
        elif mid in seen_ids:
            errors.append(f"Duplicate match_id: {mid}")
        seen_ids.add(mid)

        if match["bracket"] not in VALID_BRACKETS:
            errors.append(f"Invalid bracket '{match['bracket']}' for {mid}")
        if match["status"] not in VALID_STATUSES:
            errors.append(f"Invalid status '{match['status']}' for {mid}")

        for next_field in ("winner_next_match_id", "loser_next_match_id"):
            target = match[next_field]
            if target and target not in matches_by_id:
                errors.append(f"Missing target match '{target}' referenced by {mid}")

        ta = match["team_a"]
        tb = match["team_b"]
        if ta and tb and ta != BYE_SLOT and ta == tb:
            errors.append(f"Team {ta} appears twice in {mid}")

        for tid in (ta, tb):
            if tid and tid != BYE_SLOT:
                if get_team(tid) is None:
                    errors.append(f"Unregistered team {tid} in {mid}")
                if match["status"] in ACTIVE_STATUSES:
                    if tid in active_teams:
                        errors.append(
                            f"Team {tid} appears in multiple active matches: "
                            f"{active_teams[tid]} and {mid}"
                        )
                    active_teams[tid] = mid

        if match["status"] == "completed":
            if match["winner_id"] not in {ta, tb} or match["loser_id"] not in {ta, tb}:
                errors.append(f"Invalid winner/loser recorded in completed match {mid}")
            if match["winner_id"] == match["loser_id"]:
                errors.append(f"Winner and loser match in {mid}")
            if match["score_a"] is None or match["score_b"] is None:
                errors.append(f"Completed match {mid} is missing map scores")
            elif match["score_a"] < 0 or match["score_b"] < 0:
                errors.append(f"Completed match {mid} has negative map scores")
            elif not match["is_forfeit"]:
                if match["bracket"] in {"upper", "lower"}:
                    if (
                        max(match["score_a"], match["score_b"]) != 2
                        or min(match["score_a"], match["score_b"]) > 1
                    ):
                        errors.append(f"Invalid BO3 map score in {mid}")
                    elif match["winner_id"] != (
                        ta if match["score_a"] > match["score_b"] else tb
                    ):
                        errors.append(f"Winner does not match scores in {mid}")
                elif mid == "GF1":
                    try:
                        expected_winner = _grand_final_winner(
                            ta, tb, match["score_a"], match["score_b"]
                        )
                        if match["winner_id"] != expected_winner:
                            errors.append(f"Winner does not match scores in {mid}")
                    except ValueError as exc:
                        errors.append(f"Invalid Grand Final score in {mid}: {exc}")

            next_match_id = match["winner_next_match_id"]
            if next_match_id:
                next_match = matches_by_id.get(next_match_id)
                slot = match["winner_next_slot"]
                assigned = (
                    next_match.get(f"team_{slot}", "")
                    if next_match is not None and slot in {"a", "b"}
                    else ""
                )
                if assigned != match["winner_id"]:
                    errors.append(
                        f"Winner progression from {mid} is inconsistent with {next_match_id}"
                    )

    return {
        "valid": len(errors) == 0,
        "match_count": len(rows),
        "errors": errors,
    }


def reset_bracket() -> dict:
    """Reset an existing bracket back to its initial Round 1 seeded state."""
    rows = [_normalize_row(r) for r in _read_raw(BRACKET_CSV)]
    if not rows:
        raise ValueError("No bracket exists to reset")

    ub_r1 = sorted(
        (r for r in rows if r["bracket"] == "upper" and r["round_number"] == 1),
        key=lambda r: r["match_number"],
    )
    if not ub_r1:
        raise ValueError("Existing bracket is missing Upper Bracket Round 1")

    participants: list[tuple[str, int]] = []
    seen: set[str] = set()
    for match in ub_r1:
        for tkey, skey in (("team_a", "seed_a"), ("team_b", "seed_b")):
            tid = match[tkey]
            if tid and tid != BYE_SLOT and tid not in seen:
                seen.add(tid)
                seed_rec = get_team_seed(tid)
                seed_val = (
                    seed_rec["seed"]
                    if seed_rec is not None
                    else (match[skey] if match[skey] is not None else len(participants) + 1)
                )
                participants.append((tid, seed_val))

    if len(participants) < 2:
        raise ValueError("Cannot reset bracket with fewer than 2 initial participants")

    participants.sort(key=lambda item: (item[1], item[0]))
    fresh_matches = _build_double_elimination_matches(participants)
    _atomic_write_raw(BRACKET_CSV, [_to_csv_row(m) for m in fresh_matches])
    return _format_bracket_summary(fresh_matches)


def clear_bracket() -> None:
    """Remove all bracket match records from the brackets CSV."""
    _atomic_write_raw(BRACKET_CSV, [])
