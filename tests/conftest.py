import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


@pytest.fixture(scope="session")
def data_dir():
    return DATA


@pytest.fixture(scope="session")
def msa_result():
    from redline.pipeline import compare_files
    return compare_files(DATA / "msa_v1.md", DATA / "msa_v2.md", title="MSA")


@pytest.fixture(scope="session")
def nda_result():
    from redline.pipeline import compare_files
    return compare_files(DATA / "nda_v1.txt", DATA / "nda_v2.txt", title="NDA")


def by_heading(result, heading):
    return next(c for c in result.changes if c.heading == heading)
