import os
from pathlib import Path
import subprocess
import sys


def test_config_accepts_an_isolated_data_directory(tmp_path):
    environment = os.environ.copy()
    environment["CS084_DATA_DIR"] = str(tmp_path / "demo-data")
    result = subprocess.run(
        [
            sys.executable,
            "-c",
            "import config; print(config.TEAMS_CSV); print(config.MAP_RESULTS_CSV)",
        ],
        capture_output=True,
        check=True,
        env=environment,
        text=True,
    )

    lines = result.stdout.splitlines()
    assert Path(lines[0]) == tmp_path / "demo-data" / "teams.csv"
    assert Path(lines[1]) == tmp_path / "demo-data" / "map_results.csv"
