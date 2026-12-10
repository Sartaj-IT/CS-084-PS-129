
import pytest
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

    reopened = disputes.reopen_dispute(dispute_id)
    assert reopened["status"] == "open"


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
