"""Test setup: temp DB, no Sarvam key, demo seed on. Env is set before app import."""
import os
import tempfile

_tmp = tempfile.mkdtemp(prefix="hisaab-test-")
os.environ["DATABASE_PATH"] = os.path.join(_tmp, "test.db")
os.environ.pop("DATABASE_URL", None)
# TEST_DATABASE_URL=postgresql://... runs the whole suite on Postgres (schema is wiped first)
_pg = os.environ.get("TEST_DATABASE_URL", "").strip()
if _pg:
    import psycopg
    with psycopg.connect(_pg, autocommit=True) as _c:
        _c.execute("DROP SCHEMA public CASCADE")
        _c.execute("CREATE SCHEMA public")
    os.environ["DATABASE_URL"] = _pg
os.environ["DEMO_SEED"] = "true"
os.environ.pop("SARVAM_API_KEY", None)

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402


@pytest.fixture(scope="session")
def client():
    with TestClient(app) as c:  # runs lifespan -> creates DB and seeds worker 1
        yield c


@pytest.fixture()
def conn(client):  # `client` first so the app lifespan has initialised/seeded the DB
    from app import db
    db.init_db()
    with db.get_conn() as c:
        yield c
