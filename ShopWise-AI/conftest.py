"""pytest setup: make the project importable and give every test its own empty database."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))


@pytest.fixture()
def db(tmp_path, monkeypatch):
    monkeypatch.setenv("SHOPWISE_DB", str(tmp_path / "test.db"))
    from database import db as database

    database.init_db()
    database.save_profile("Test Shop", "Grocery / General Store")
    return database
