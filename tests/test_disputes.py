
import pytest
from datetime import datetime, timedelta, timezone
import modules.disputes as disputes


@pytest.fixture
def setup_disputes(tmp_path, monkeypatch):
    monkeypatch.setattr(
        disputes, "DISPUTES_CSV", tmp_path / "disputes.csv"
    )
    monkeypatch.setattr(
        disputes,
        "get_match",
        lambda match_id: {
            "match_id": match_id,
            "team_a": "T1",
            "team_b": "T2",
            "status": "completed",
            "updated_at": datetime.now(timezone.utc).isoformat(),
        },
    )


def test_create_dispute(setup_disputes):
    result = disputes.create_dispute(
        "M1", "T1", "Incorrect match result"
    )
    assert result["status"] == "open"
    assert result["match_id"] == "M1"
    assert result["team_id"] == "T1"


def test_reject_non_participating_team(setup_disputes):
    with pytest.raises(ValueError):
        disputes.create_dispute(
            "M1", "T3", "Incorrect result"
        )


def test_dispute_status_workflow(setup_disputes):
    created = disputes.create_dispute(
        "M1", "T1", "Score issue"
    )
    dispute_id = created["dispute_id"]

    reviewed = disputes.start_dispute_review(dispute_id)
    assert reviewed["status"] == "under_review"

    resolved = disputes.resolve_dispute(
        dispute_id, "Score verified", "Official"
    )
    assert resolved["status"] == "resolved"
    assert resolved["resolved_by"] == "Official"

    with pytest.raises(ValueError, match="Cannot change dispute"):
        disputes.reopen_dispute(dispute_id)


def test_reject_dispute(setup_disputes):
    created = disputes.create_dispute(
        "M1", "T2", "Possible rule violation"
    )

    disputes.start_dispute_review(created["dispute_id"])

    result = disputes.reject_dispute(
        created["dispute_id"],
        "Insufficient evidence",
        "Admin",
    )

    assert result["status"] == "rejected"
    assert result["resolved_by"] == "Admin"


def test_cannot_resolve_open_dispute_directly(setup_disputes):
    created = disputes.create_dispute(
        "M1", "T1", "Score issue"
    )

    with pytest.raises(ValueError):
        disputes.resolve_dispute(
            created["dispute_id"], "Resolved", "Admin"
        )


def test_list_disputes_by_status(setup_disputes):
    disputes.create_dispute("M1", "T1", "Issue one")
    disputes.create_dispute("M2", "T2", "Issue two")

    results = disputes.list_disputes(status="open")

    assert len(results) == 2
    assert all(item["status"] == "open" for item in results)


def test_dispute_persistence(setup_disputes):
    created = disputes.create_dispute(
        "M1", "T1", "Persistence test"
    )

    saved = disputes.get_dispute(created["dispute_id"])

    assert saved["description"] == "Persistence test"


def test_dispute_deadline_accepts_exactly_thirty_minutes(setup_disputes):
    result_time = datetime.fromisoformat(
        disputes.get_match("M1")["updated_at"]
    )
    filed_at = result_time + timedelta(minutes=30)

    record = disputes.create_dispute(
        "M1", "T1", "Within deadline", submitted_at=filed_at
    )

    assert record["status"] == "open"


def test_dispute_after_thirty_minutes_is_rejected(setup_disputes):
    result_time = datetime.fromisoformat(
        disputes.get_match("M1")["updated_at"]
    )
    filed_at = result_time + timedelta(minutes=30, seconds=1)
    with pytest.raises(ValueError, match="within 30 minutes"):
        disputes.create_dispute(
            "M1", "T1", "Late filing", submitted_at=filed_at
        )


def test_open_dispute_blocks_dependent_bracket_match(setup_disputes, monkeypatch):
    disputes.create_dispute("UB-R1-M1", "T1", "Score issue")
    monkeypatch.setattr(
        "modules.bracket.get_bracket",
        lambda: {
            "matches": [
                {
                    "match_id": "UB-R1-M1",
                    "winner_next_match_id": "UB-R2-M1",
                    "loser_next_match_id": "LB-R1-M1",
                },
                {
                    "match_id": "UB-R2-M1",
                    "winner_next_match_id": "GF1",
                    "loser_next_match_id": "LB-R2-M1",
                },
            ]
        },
    )

    with pytest.raises(ValueError, match="blocked by open dispute"):
        disputes.ensure_match_not_blocked("GF1")
