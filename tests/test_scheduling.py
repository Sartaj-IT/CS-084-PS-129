
import pytest
import modules.scheduling as scheduling
import sys
import main as cli_main


@pytest.fixture
def setup_scheduling(tmp_path, monkeypatch):
    monkeypatch.setattr(
        scheduling, "SCHEDULE_CSV", tmp_path / "schedule.csv"
    )

    matches = {
        "M1": {
            "match_id": "M1",
            "team_a": "T1",
            "team_b": "T2",
            "status": "scheduled",
        },
        "M2": {
            "match_id": "M2",
            "team_a": "T3",
            "team_b": "T4",
            "status": "scheduled",
        },
    }

    monkeypatch.setattr(
        scheduling,
        "get_match",
        lambda match_id: matches[match_id],
    )


def test_schedule_match(setup_scheduling):
    result = scheduling.schedule_match(
        "M1", "2026-12-15", "10:00", venue="Arena 1"
    )

    assert result["match_id"] == "M1"
    assert result["status"] == "scheduled"
    assert result["venue"] == "Arena 1"


def test_get_schedule(setup_scheduling):
    scheduling.schedule_match(
        "M1", "2026-12-15", "10:00"
    )

    result = scheduling.get_schedule("M1")

    assert result["scheduled_date"] == "2026-12-15"
    assert result["scheduled_time"] == "10:00"


def test_invalid_date(setup_scheduling):
    with pytest.raises(ValueError):
        scheduling.schedule_match(
            "M1", "15-12-2026", "10:00"
        )


def test_invalid_time(setup_scheduling):
    with pytest.raises(ValueError):
        scheduling.schedule_match(
            "M1", "2026-12-15", "10 AM"
        )


def test_duplicate_schedule(setup_scheduling):
    scheduling.schedule_match(
        "M1", "2026-12-15", "10:00"
    )

    with pytest.raises(ValueError):
        scheduling.schedule_match(
            "M1", "2026-12-16", "11:00"
        )


def test_cancel_schedule(setup_scheduling):
    scheduling.schedule_match(
        "M1", "2026-12-15", "10:00"
    )

    result = scheduling.cancel_schedule("M1")

    assert result["status"] == "cancelled"


def test_list_schedule(setup_scheduling):
    scheduling.schedule_match(
        "M1", "2026-12-15", "10:00"
    )
    scheduling.schedule_match(
        "M2", "2026-12-16", "11:00"
    )

    results = scheduling.list_schedule()

    assert len(results) == 2
    assert results[0]["scheduled_date"] == "2026-12-15"


def test_team_time_conflict(setup_scheduling):
    scheduling.schedule_match(
        "M1", "2026-12-15", "10:00", venue="Arena 1"
    )

    # Different match, same team and same time.
    scheduling.get_match = lambda match_id: {
        "match_id": match_id,
        "team_a": "T1",
        "team_b": "T3",
        "status": "scheduled",
    }

    with pytest.raises(ValueError):
        scheduling.schedule_match(
            "M2", "2026-12-15", "10:00", venue="Arena 2"
        )


def test_team_must_have_sixty_minutes_rest_between_series(setup_scheduling):
    scheduling.schedule_match(
        "M1", "2026-12-15", "10:00", timezone="Asia/Kolkata"
    )
    scheduling.get_match = lambda match_id: {
        "match_id": match_id,
        "team_a": "T1",
        "team_b": "T3",
        "status": "scheduled",
    }

    with pytest.raises(ValueError, match="60 minutes"):
        scheduling.schedule_match(
            "M2", "2026-12-15", "10:59", timezone="Asia/Kolkata"
        )

    result = scheduling.schedule_match(
        "M2", "2026-12-15", "11:00", timezone="Asia/Kolkata"
    )
    assert result["status"] == "scheduled"


def test_maximum_eight_series_per_day(setup_scheduling):
    scheduling.get_match = lambda match_id: {
        "match_id": match_id,
        "team_a": f"A{match_id}",
        "team_b": f"B{match_id}",
        "status": "scheduled",
    }
    for number in range(1, 9):
        scheduling.schedule_match(
            f"M{number}",
            "2026-12-15",
            f"{number:02}:00",
            timezone="Asia/Kolkata",
        )

    with pytest.raises(ValueError, match="maximum of 8"):
        scheduling.schedule_match(
            "M9", "2026-12-15", "09:00", timezone="Asia/Kolkata"
        )


def test_server_selection_uses_lowest_average_supplied_ping(setup_scheduling):
    regions = {"T1": "west", "T2": "south"}
    pings = {
        "west": {"server-a": 20, "server-b": 60},
        "south": {"server-a": 80, "server-b": 20},
    }

    assert scheduling.select_server_by_ping("T1", "T2", regions, pings) == "server-b"
    result = scheduling.schedule_match(
        "M1",
        "2026-12-15",
        "10:00",
        team_regions=regions,
        regional_ping_table=pings,
    )
    assert result["server"] == "server-b"


def test_server_selection_rejects_missing_or_invalid_ping_data():
    with pytest.raises(ValueError, match="required"):
        scheduling.select_server_by_ping(
            "T1", "T2", {"T1": "west"}, {"west": {"server-a": 10}}
        )
    with pytest.raises(ValueError, match="finite and non-negative"):
        scheduling.select_server_by_ping(
            "T1",
            "T2",
            {"T1": "west", "T2": "south"},
            {
                "west": {"server-a": -1},
                "south": {"server-a": 10},
            },
        )


def test_csv_loaders_read_explicit_team_regions_and_ping_measurements(tmp_path):
    regions = tmp_path / "regions.csv"
    regions.write_text(
        "team_id,region\nT1,west\nT2,south\n",
        encoding="utf-8",
    )
    pings = tmp_path / "pings.csv"
    pings.write_text(
        "region,server,ping_ms\nwest,server-a,20\nsouth,server-a,80\n",
        encoding="utf-8",
    )

    loaded_regions = scheduling.load_team_regions(regions)
    loaded_pings = scheduling.load_regional_ping_table(pings)
    assert loaded_regions == {"T1": "west", "T2": "south"}
    assert scheduling.select_server_by_ping(
        "T1", "T2", loaded_regions, loaded_pings
    ) == "server-a"


def test_ping_csv_rejects_duplicate_region_server_pair(tmp_path):
    pings = tmp_path / "pings.csv"
    pings.write_text(
        "region,server,ping_ms\nwest,server-a,20\nwest,server-a,30\n",
        encoding="utf-8",
    )

    with pytest.raises(ValueError, match="Duplicate ping"):
        scheduling.load_regional_ping_table(pings)


def test_schedule_match_cli_uses_supplied_region_and_ping_csvs(
    setup_scheduling, tmp_path, monkeypatch, capsys
):
    regions = tmp_path / "regions.csv"
    regions.write_text(
        "team_id,region\nT1,west\nT2,south\n",
        encoding="utf-8",
    )
    pings = tmp_path / "pings.csv"
    pings.write_text(
        "region,server,ping_ms\n"
        "west,server-a,20\nsouth,server-a,80\n"
        "west,server-b,60\nsouth,server-b,20\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "main.py",
            "schedule-match",
            "M1",
            "2026-12-15",
            "10:00",
            "--team-regions",
            str(regions),
            "--ping-table",
            str(pings),
        ],
    )

    cli_main.main()
    capsys.readouterr()

    assert scheduling.get_schedule("M1")["server"] == "server-b"
