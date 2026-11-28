"""Builds the full pipeline once, in a temporary directory, for all tests."""
import os
import shutil
import subprocess
import sys
from pathlib import Path

import duckdb
import pytest

from src.detect import run_detection
from src.evaluate import run_evaluation
from src.generate import generate
from src.intake import run_intake

ROOT = Path(__file__).resolve().parents[1]
SEED = 42
# dbt installed next to the running interpreter (works without an activated venv)
DBT = str(Path(sys.executable).with_name("dbt")) if Path(sys.executable).with_name("dbt").exists() \
    else shutil.which("dbt")


@pytest.fixture(scope="session")
def pipeline(tmp_path_factory):
    data = tmp_path_factory.mktemp("data")
    db = data / "outbreak.duckdb"
    generate(data, SEED)
    run_intake(data)
    env = {**os.environ, "OUTBREAK_DATA_DIR": str(data), "OUTBREAK_DB": str(db)}
    proc = subprocess.run([DBT, "build", "--profiles-dir", ".", "--target-path",
                           str(data / "dbt_target"), "--log-path", str(data / "dbt_logs")],
                          cwd=ROOT / "dbt", env=env, capture_output=True, text=True)
    assert proc.returncode == 0, proc.stdout[-3000:]
    run_detection(db)
    run_evaluation(db, data / "ground_truth.csv")
    return {"data": data, "db": db}


@pytest.fixture
def con(pipeline):
    c = duckdb.connect(str(pipeline["db"]), read_only=True)
    yield c
    c.close()
