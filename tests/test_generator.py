import hashlib
from pathlib import Path

import pandas as pd

from src.generate import generate
from tests.conftest import SEED


def tree_digest(folder: Path) -> str:
    h = hashlib.sha256()
    for p in sorted(folder.rglob("*")):
        if p.is_file():
            h.update(str(p.relative_to(folder)).encode())
            h.update(p.read_bytes())
    return h.hexdigest()


def test_same_seed_gives_identical_output(pipeline, tmp_path):
    manifest = generate(tmp_path, SEED)
    assert tree_digest(tmp_path / "landing") == tree_digest(pipeline["data"] / "landing")
    assert (tmp_path / "ground_truth.csv").read_bytes() == \
        (pipeline["data"] / "ground_truth.csv").read_bytes()
    assert manifest["rows_written"] > 200_000


def test_different_seed_gives_different_output(pipeline, tmp_path):
    generate(tmp_path, SEED + 1)
    assert tree_digest(tmp_path / "landing") != tree_digest(pipeline["data"] / "landing")


def test_ground_truth_has_three_outbreaks(pipeline):
    gt = pd.read_csv(pipeline["data"] / "ground_truth.csv")
    assert len(gt) == 3
    assert set(gt.category) == {"respiratory", "gastrointestinal", "fever"}


def test_three_reporting_formats_land(pipeline):
    exts = {p.suffix for p in (pipeline["data"] / "landing").rglob("*.*")}
    assert exts == {".csv", ".psv", ".jsonl"}
