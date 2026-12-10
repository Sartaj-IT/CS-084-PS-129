import csv
from datetime import datetime, timezone
import math
import os
from pathlib import Path
import tempfile

from config import GROUPS_CSV
from modules.eligibility import check_team_eligibility
from modules.penalties import is_cheating_disqualified
from modules.registration import get_team, list_teams
from modules.seeding import get_team_seed, list_seeds, validate_seeds


DEFAULT_GROUP_SIZE = 4
GROUP_FIELDS = ["group_name", "slot", "team_id", "seed", "is_bye", "created_at"]


def _ensure_file(path: Path) -> None:
    """Create the groups CSV file with headers if it does not exist."""
    path.parent.mkdir(parents=True, exist_ok=True)
    if not path.exists():
        with path.open("w", newline="", encoding="utf-8") as handle:
            csv.DictWriter(handle, fieldnames=GROUP_FIELDS).writeheader()


def _read_raw(path: Path) -> list[dict]:
    """Read raw CSV group records."""
    _ensure_file(path)
    with path.open("r", newline="", encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def _atomic_write_raw(path: Path, rows: list[dict]) -> None:
    """Atomically write group rows to CSV via a temporary file and os.replace."""
    path.parent.mkdir(parents=True, exist_ok=True)
    sorted_rows = sorted(
        rows,
        key=lambda row: (_group_sort_key(row["group_name"]), int(row["slot"])),
    )
    tmp_path: str | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            newline="",
            encoding="utf-8",
            dir=path.parent,
            prefix=".groups_",
            suffix=".tmp",
            delete=False,
        ) as handle:
            tmp_path = handle.name
            writer = csv.DictWriter(handle, fieldnames=GROUP_FIELDS)
            writer.writeheader()
            writer.writerows(sorted_rows)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_path, path)
    except Exception:
        if tmp_path is not None and os.path.exists(tmp_path):
            os.unlink(tmp_path)
        raise


def _group_label(index: int) -> str:
    """Convert a 0-based group index to an alphabetic label (A, B, ..., Z, AA...)."""
    if index < 0:
        raise ValueError("Group index must be non-negative")
    label = ""
    current = index
    while True:
        current, remainder = divmod(current, 26)
        label = chr(ord("A") + remainder) + label
        if current == 0:
            break
        current -= 1
    return label


def _group_sort_key(group_name: str) -> tuple[int, str]:
    """Sort group names cleanly (A..Z before AA..ZZ, fallback lexicographically)."""
    cleaned = str(group_name).strip().upper()
    if cleaned.isalpha():
        return (len(cleaned), cleaned)
    return (999, cleaned)


def _normalize_group_name(group_name: str) -> str:
    """Validate and normalize a group name."""
    if group_name is None or not isinstance(group_name, str):
        raise ValueError("Group name must be a non-empty string")
    cleaned = group_name.strip().upper()
    if not cleaned:
        raise ValueError("Group name is required")
    if not all(ch.isalnum() or ch in {"_", "-"} for ch in cleaned):
        raise ValueError(f"Invalid group name: {group_name}")
    return cleaned


def _normalize_row(row: dict) -> dict:
    """Convert a raw CSV group row into a typed dictionary."""
    is_bye = str(row.get("is_bye", "false")).lower() == "true"
    raw_seed = row.get("seed", "")
    seed = int(raw_seed) if raw_seed not in ("", None) else None
    return {
        "group_name": row["group_name"],
        "slot": int(row["slot"]),
        "team_id": row["team_id"],
        "seed": seed,
        "is_bye": is_bye,
        "created_at": row.get("created_at", ""),
    }


def _to_csv_row(record: dict) -> dict:
    """Serialize a typed group record to CSV strings."""
    return {
        "group_name": str(record["group_name"]),
        "slot": str(record["slot"]),
        "team_id": "" if record["is_bye"] else str(record["team_id"]),
        "seed": "" if record["seed"] is None else str(record["seed"]),
        "is_bye": "true" if record["is_bye"] else "false",
        "created_at": str(record.get("created_at", "")),
    }


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _resolve_seeded_teams(
    team_ids: list[str] | None,
    *,
    require_eligible: bool,
    final_lan: bool,
    filter_ineligible: bool,
) -> list[dict]:
    """Validate and collect participating seeded teams sorted by seed ascending."""
    seed_check = validate_seeds()
    if not seed_check["valid"]:
        raise ValueError(f"Invalid seed state: {'; '.join(seed_check['errors'])}")

    if team_ids is not None:
        if not isinstance(team_ids, (list, tuple, set)):
            raise ValueError("team_ids must be a sequence of team IDs")
        if len(team_ids) == 0:
            raise ValueError("At least one team ID is required")
        seen: set[str] = set()
        candidates: list[dict] = []
        for raw_tid in team_ids:
            if raw_tid is None or not str(raw_tid).strip():
                raise ValueError("Team ID cannot be blank")
            cleaned = str(raw_tid).strip()
            if cleaned in seen:
                raise ValueError(f"Duplicate team ID in input: {cleaned}")
            seen.add(cleaned)
            if get_team(cleaned) is None:
                raise KeyError(f"Team does not exist: {cleaned}")
            seed_rec = get_team_seed(cleaned)
            if seed_rec is None:
                raise ValueError(f"Team {cleaned} does not have a seed")
            candidates.append(seed_rec)
    else:
        candidates = list_seeds()
        if not candidates:
            raise ValueError("No seeded teams found; seed teams before generating groups")

    eligible_seeded: list[dict] = []
    seen_seeds: set[int] = set()
    for seed_rec in candidates:
        tid = seed_rec["team_id"]
        seed_num = seed_rec["seed"]
        if seed_num < 1 or seed_num in seen_seeds:
            raise ValueError(f"Invalid or duplicate seed {seed_num} for team {tid}")
        seen_seeds.add(seed_num)

        if is_cheating_disqualified(tid):
            if filter_ineligible:
                continue
            raise ValueError(f"Disqualified team cannot be assigned to a group: {tid}")

        if require_eligible:
            eligibility = check_team_eligibility(tid, final_lan=final_lan)
            if not eligibility["eligible"]:
                if filter_ineligible:
                    continue
                raise ValueError(
                    f"Team {tid} is not eligible for group stage: {eligibility['reason']}"
                )

        eligible_seeded.append(seed_rec)

    if not eligible_seeded:
        raise ValueError("No eligible seeded teams available for group generation")

    eligible_seeded.sort(key=lambda item: (item["seed"], item["team_id"]))
    return eligible_seeded


def _normalized_organisation(team_id: str) -> str | None:
    """Return a case-insensitive organisation key; blank legacy values are unknown."""
    team = get_team(team_id) or {}
    value = team.get("organisation", "")
    cleaned = " ".join(str(value).split()).casefold()
    return cleaned or None


def _organisation_conflicts(records: list[dict],
                            organisations: dict[str, str | None]) -> int:
    """Count repeated organisation entries in one group's team list."""
    counts: dict[str, int] = {}
    for record in records:
        organisation = organisations[record["team_id"]]
        if organisation is not None:
            counts[organisation] = counts.get(organisation, 0) + 1
    return sum(count - 1 for count in counts.values() if count > 1)


def _resolve_organisation_conflicts(
    buckets: dict[str, list[dict]],
) -> tuple[dict[str, list[dict]], list[dict]]:
    """Resolve same-organisation group conflicts using deterministic seed swaps."""
    organisations = {
        record["team_id"]: _normalized_organisation(record["team_id"])
        for records in buckets.values()
        for record in records
    }
    initial = {
        name: sorted(records, key=lambda record: (record["seed"], record["team_id"]))
        for name, records in buckets.items()
    }
    failed_states: set[tuple[tuple[str, ...], ...]] = set()
    group_names = tuple(initial)

    def state_key(state: dict[str, list[dict]]) -> tuple[tuple[str, ...], ...]:
        return tuple(
            tuple(record["team_id"] for record in state[name])
            for name in group_names
        )

    def find_conflict(state: dict[str, list[dict]]) -> tuple[str, dict] | None:
        for group_name in group_names:
            seen: set[str] = set()
            for record in state[group_name]:
                organisation = organisations[record["team_id"]]
                if organisation is None:
                    continue
                if organisation in seen:
                    return group_name, record
                seen.add(organisation)
        return None

    def search(state: dict[str, list[dict]],
               swaps: list[dict]) -> tuple[dict[str, list[dict]], list[dict]] | None:
        conflict = find_conflict(state)
        if conflict is None:
            return state, swaps

        key = state_key(state)
        if key in failed_states:
            return None
        conflict_group, conflicting_team = conflict
        before_total = sum(
            _organisation_conflicts(records, organisations)
            for records in state.values()
        )

        candidates = [
            (group_name, record)
            for group_name in group_names
            if group_name != conflict_group
            for record in state[group_name]
        ]
        candidates.sort(
            key=lambda item: (
                item[1]["seed"] <= conflicting_team["seed"],
                item[1]["seed"],
                item[1]["team_id"],
                item[0],
            )
        )

        for candidate_group, candidate_team in candidates:
            next_state = {name: list(records) for name, records in state.items()}
            next_state[conflict_group].remove(conflicting_team)
            next_state[candidate_group].remove(candidate_team)
            next_state[conflict_group].append(candidate_team)
            next_state[candidate_group].append(conflicting_team)
            for name in (conflict_group, candidate_group):
                next_state[name].sort(
                    key=lambda record: (record["seed"], record["team_id"])
                )

            old_conflict_count = (
                _organisation_conflicts(state[conflict_group], organisations)
                + _organisation_conflicts(state[candidate_group], organisations)
            )
            new_conflict_count = (
                _organisation_conflicts(next_state[conflict_group], organisations)
                + _organisation_conflicts(next_state[candidate_group], organisations)
            )
            if new_conflict_count >= old_conflict_count:
                continue

            after_total = sum(
                _organisation_conflicts(records, organisations)
                for records in next_state.values()
            )
            if after_total >= before_total:
                continue

            next_swaps = swaps + [{
                "team_id": conflicting_team["team_id"],
                "from_group": conflict_group,
                "swapped_with": candidate_team["team_id"],
                "to_group": candidate_group,
            }]
            resolved = search(next_state, next_swaps)
            if resolved is not None:
                return resolved

        failed_states.add(key)
        return None

    resolved = search(initial, [])
    if resolved is None:
        raise ValueError(
            "Cannot resolve organisation conflicts without creating another conflict"
        )
    return resolved


def generate_groups(
    team_ids: list[str] | None = None,
    *,
    group_size: int = DEFAULT_GROUP_SIZE,
    num_groups: int | None = None,
    include_byes: bool = False,
    require_eligible: bool = False,
    final_lan: bool = False,
    filter_ineligible: bool = False,
) -> dict:
    """Generate balanced groups from seeded teams using snake seeding."""
    if isinstance(group_size, bool) or not isinstance(group_size, int) or group_size < 2:
        raise ValueError("group_size must be an integer >= 2")

    if num_groups is not None:
        if isinstance(num_groups, bool) or not isinstance(num_groups, int) or num_groups < 1:
            raise ValueError("num_groups must be a positive integer (>= 1)")

    seeded_teams = _resolve_seeded_teams(
        team_ids,
        require_eligible=require_eligible,
        final_lan=final_lan,
        filter_ineligible=filter_ineligible,
    )
    total_teams = len(seeded_teams)

    if num_groups is not None:
        group_count = num_groups
        if group_count > total_teams:
            raise ValueError("Number of groups cannot exceed number of teams")
    else:
        group_count = max(1, math.ceil(total_teams / group_size))

    group_names = [_group_label(idx) for idx in range(group_count)]
    buckets: dict[str, list[dict]] = {name: [] for name in group_names}

    # Snake seeding: alternate direction each round to balance seed strength.
    for idx, seed_rec in enumerate(seeded_teams):
        round_idx = idx // group_count
        pos_in_round = idx % group_count
        group_idx = (
            pos_in_round
            if round_idx % 2 == 0
            else (group_count - 1 - pos_in_round)
        )
        buckets[group_names[group_idx]].append(seed_rec)

    buckets, organisation_swaps = _resolve_organisation_conflicts(buckets)

    target_slot_size = max(group_size, math.ceil(total_teams / group_count))
    if num_groups is not None:
        target_slot_size = math.ceil(total_teams / group_count)

    timestamp = _now_iso()
    assignments: list[dict] = []
    grouped_result: dict[str, list[dict]] = {}
    total_byes = 0

    for name in group_names:
        members = buckets[name]
        group_records: list[dict] = []
        for slot_idx, seed_rec in enumerate(members, start=1):
            rec = {
                "group_name": name,
                "slot": slot_idx,
                "team_id": seed_rec["team_id"],
                "seed": seed_rec["seed"],
                "is_bye": False,
                "created_at": timestamp,
            }
            group_records.append(rec)
            assignments.append(rec)

        if include_byes:
            next_slot = len(members) + 1
            while next_slot <= target_slot_size:
                bye_rec = {
                    "group_name": name,
                    "slot": next_slot,
                    "team_id": "",
                    "seed": None,
                    "is_bye": True,
                    "created_at": timestamp,
                }
                group_records.append(bye_rec)
                assignments.append(bye_rec)
                total_byes += 1
                next_slot += 1

        grouped_result[name] = group_records

    _atomic_write_raw(GROUPS_CSV, [_to_csv_row(item) for item in assignments])
    return {
        "group_size": group_size,
        "num_groups": group_count,
        "total_teams": total_teams,
        "total_byes": total_byes,
        "groups": grouped_result,
        "assignments": assignments,
        "organisation_swaps": organisation_swaps,
    }


def list_groups(*, include_byes: bool = False) -> dict[str, list[dict]]:
    """Return all persisted groups mapped by group_name."""
    rows = [_normalize_row(row) for row in _read_raw(GROUPS_CSV)]
    groups: dict[str, list[dict]] = {}
    for row in rows:
        if not include_byes and row["is_bye"]:
            continue
        groups.setdefault(row["group_name"], []).append(row)
    for name in groups:
        groups[name].sort(key=lambda item: item["slot"])
    return dict(sorted(groups.items(), key=lambda item: _group_sort_key(item[0])))


def get_group(group_name: str, *, include_byes: bool = False) -> list[dict]:
    """Return the slot assignments for a specific group."""
    normalized = _normalize_group_name(group_name)
    groups = list_groups(include_byes=include_byes)
    if normalized not in groups:
        raise KeyError(f"Group does not exist: {normalized}")
    return groups[normalized]


def get_team_group(team_id: str) -> dict | None:
    """Return a team's group assignment record, or None if not assigned."""
    if team_id is None:
        return None
    cleaned = str(team_id).strip()
    if not cleaned:
        return None
    for row in _read_raw(GROUPS_CSV):
        norm = _normalize_row(row)
        if not norm["is_bye"] and norm["team_id"] == cleaned:
            return norm
    return None


def assign_team_to_group(
    team_id: str,
    group_name: str,
    *,
    slot: int | None = None,
    require_eligible: bool = False,
    final_lan: bool = False,
) -> dict:
    """Manually assign a seeded team to a group without allowing duplicates."""
    if team_id is None or not str(team_id).strip():
        raise ValueError("Team ID is required")
    cleaned_tid = str(team_id).strip()
    normalized_group = _normalize_group_name(group_name)

    if get_team(cleaned_tid) is None:
        raise KeyError(f"Team does not exist: {cleaned_tid}")
    if is_cheating_disqualified(cleaned_tid):
        raise ValueError(f"Disqualified team cannot be assigned to a group: {cleaned_tid}")
    seed_rec = get_team_seed(cleaned_tid)
    if seed_rec is None:
        raise ValueError(f"Team {cleaned_tid} does not have a seed")
    if require_eligible:
        eligibility = check_team_eligibility(cleaned_tid, final_lan=final_lan)
        if not eligibility["eligible"]:
            raise ValueError(
                f"Team {cleaned_tid} is not eligible: {eligibility['reason']}"
            )

    rows = [_normalize_row(row) for row in _read_raw(GROUPS_CSV)]
    for row in rows:
        if not row["is_bye"] and row["team_id"] == cleaned_tid:
            raise ValueError(
                f"Team {cleaned_tid} is already assigned to group {row['group_name']}"
            )

    group_rows = [row for row in rows if row["group_name"] == normalized_group]
    new_organisation = _normalized_organisation(cleaned_tid)
    if new_organisation is not None and any(
        not row["is_bye"]
        and _normalized_organisation(row["team_id"]) == new_organisation
        for row in group_rows
    ):
        raise ValueError(
            f"Organisation conflict: {cleaned_tid} shares an organisation "
            f"with a team already in group {normalized_group}"
        )
    if slot is not None:
        if isinstance(slot, bool) or not isinstance(slot, int) or slot < 1:
            raise ValueError("Slot must be a positive integer (>= 1)")
        target_slot = slot
        occupant = next((row for row in group_rows if row["slot"] == target_slot), None)
        if occupant is not None and not occupant["is_bye"]:
            raise ValueError(
                f"Group {normalized_group} slot {target_slot} is already occupied by {occupant['team_id']}"
            )
        rows = [
            row
            for row in rows
            if not (row["group_name"] == normalized_group and row["slot"] == target_slot)
        ]
    else:
        bye_slot = next((row["slot"] for row in group_rows if row["is_bye"]), None)
        if bye_slot is not None:
            target_slot = bye_slot
            rows = [
                row
                for row in rows
                if not (row["group_name"] == normalized_group and row["slot"] == target_slot)
            ]
        else:
            existing_slots = [row["slot"] for row in group_rows]
            target_slot = max(existing_slots, default=0) + 1

    record = {
        "group_name": normalized_group,
        "slot": target_slot,
        "team_id": cleaned_tid,
        "seed": seed_rec["seed"],
        "is_bye": False,
        "created_at": _now_iso(),
    }
    rows.append(record)
    _atomic_write_raw(GROUPS_CSV, [_to_csv_row(item) for item in rows])
    return record


def validate_groups(
    expected_team_ids: list[str] | None = None,
    *,
    require_eligible: bool = False,
    final_lan: bool = False,
) -> dict:
    """Validate persisted group assignments for duplicates, seeds, and coverage."""
    rows = [_normalize_row(row) for row in _read_raw(GROUPS_CSV)]
    errors: list[str] = []
    seen_teams: set[str] = set()
    seen_slots: set[tuple[str, int]] = set()

    for row in rows:
        key = (row["group_name"], row["slot"])
        if key in seen_slots:
            errors.append(f"Duplicate slot {row['slot']} in group {row['group_name']}")
        seen_slots.add(key)

        if row["is_bye"]:
            continue

        tid = row["team_id"]
        if not tid:
            errors.append(f"Blank team_id in group {row['group_name']} slot {row['slot']}")
            continue
        if tid in seen_teams:
            errors.append(f"Duplicate team assignment across groups: {tid}")
        seen_teams.add(tid)

        if get_team(tid) is None:
            errors.append(f"Unregistered team in groups: {tid}")
        seed_rec = get_team_seed(tid)
        if seed_rec is None:
            errors.append(f"Missing seed for grouped team: {tid}")
        elif row["seed"] != seed_rec["seed"]:
            errors.append(
                f"Seed mismatch for team {tid}: group has {row['seed']}, seeding has {seed_rec['seed']}"
            )
        if is_cheating_disqualified(tid):
            errors.append(f"Disqualified team in groups: {tid}")

    organisations_by_group: dict[str, set[str]] = {}
    for row in rows:
        if row["is_bye"]:
            continue
        organisation = _normalized_organisation(row["team_id"])
        if organisation is None:
            continue
        seen = organisations_by_group.setdefault(row["group_name"], set())
        if organisation in seen:
            errors.append(
                f"Organisation conflict in group {row['group_name']}: {organisation}"
            )
        seen.add(organisation)

    if expected_team_ids is not None:
        expected = {str(tid).strip() for tid in expected_team_ids if str(tid).strip()}
    elif require_eligible:
        expected = {
            team["team_id"]
            for team in list_teams()
            if not is_cheating_disqualified(team["team_id"])
            and check_team_eligibility(team["team_id"], final_lan=final_lan)["eligible"]
        }
    else:
        expected = set()

    if expected:
        missing = sorted(expected - seen_teams)
        unexpected = sorted(seen_teams - expected)
        if missing:
            errors.append(f"Eligible/expected teams missing from groups: {', '.join(missing)}")
        if unexpected:
            errors.append(f"Unexpected teams in groups: {', '.join(unexpected)}")

    return {
        "valid": len(errors) == 0,
        "team_count": len(seen_teams),
        "group_count": len({row["group_name"] for row in rows}),
        "errors": errors,
    }


def generate_round_robin_pairings(group_name: str | None = None) -> dict[str, list[dict]]:
    """Generate deterministic round-robin pairings (with byes for odd group sizes)."""
    groups = list_groups(include_byes=False)
    if group_name is not None:
        normalized = _normalize_group_name(group_name)
        if normalized not in groups:
            raise KeyError(f"Group does not exist: {normalized}")
        target_groups = {normalized: groups[normalized]}
    else:
        target_groups = groups

    schedule: dict[str, list[dict]] = {}
    for gname, members in target_groups.items():
        team_list: list[str | None] = [item["team_id"] for item in members]
        if len(team_list) < 2:
            schedule[gname] = []
            continue
        if len(team_list) % 2 == 1:
            team_list.append(None)  # Bye slot

        num_teams = len(team_list)
        rounds = num_teams - 1
        half = num_teams // 2
        rotating = list(team_list)
        pairings: list[dict] = []

        for round_num in range(1, rounds + 1):
            for idx in range(half):
                t1 = rotating[idx]
                t2 = rotating[num_teams - 1 - idx]
                if t1 is None or t2 is None:
                    bye_team = t2 if t1 is None else t1
                    pairings.append(
                        {
                            "group_name": gname,
                            "round": round_num,
                            "team_a": bye_team,
                            "team_b": None,
                            "is_bye": True,
                        }
                    )
                else:
                    pairings.append(
                        {
                            "group_name": gname,
                            "round": round_num,
                            "team_a": t1,
                            "team_b": t2,
                            "is_bye": False,
                        }
                    )
            rotating = [rotating[0]] + [rotating[-1]] + rotating[1:-1]

        schedule[gname] = pairings
    return schedule


def clear_groups() -> None:
    """Remove all group assignments from the groups CSV."""
    _atomic_write_raw(GROUPS_CSV, [])
