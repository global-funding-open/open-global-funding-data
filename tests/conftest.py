import copy
import shutil
from datetime import datetime, timezone

import pytest

from common import FOLDERS, ROOT, read_json

NOW = datetime(2026, 12, 22, 12, 0, tzinfo=timezone.utc)


@pytest.fixture
def now():
    return NOW


@pytest.fixture
def make():
    """Build a valid record with some fields changed: make(deadline={...}, id="...")."""
    base = read_json(ROOT / "tests" / "fixtures" / "record.json")

    def _make(**changes):
        record = copy.deepcopy(base)
        for key, value in changes.items():
            if value is None:
                record.pop(key, None)
            else:
                record[key] = value
        return record

    return _make


@pytest.fixture
def repo(tmp_path):
    """A copy of the repository with no listings in it."""
    for name in ("config", "schema", "docs"):
        shutil.copytree(ROOT / name, tmp_path / name)
    for name in (*(f"data/{folder}" for folder in FOLDERS.values()), "data/archive", "pending", "dist"):
        (tmp_path / name).mkdir(parents=True)
    return tmp_path
