"""Configuration des tests : base PostgreSQL/PostGIS dédiée (TEST_DATABASE_URL).

Les tests exigent une vraie base PostGIS : les requêtes spatiales ne peuvent pas être simulées.
"""

import os

TEST_DB = os.environ.get(
    "TEST_DATABASE_URL", "postgresql+psycopg://taxonomia:taxonomia@localhost:5432/taxonomia_test"
)
os.environ["DATABASE_URL"] = TEST_DB  # avant tout import de taxonomia
os.environ.setdefault("JWT_SECRET", "tests-secret-tests-secret-tests-secret-0123")
os.environ.pop("REDIS_URL", None)
import tempfile  # noqa: E402

os.environ["STORAGE_DIR"] = tempfile.mkdtemp(prefix="taxonomia-files-")

from pathlib import Path  # noqa: E402

import pytest  # noqa: E402
from alembic import command  # noqa: E402
from alembic.config import Config  # noqa: E402
from fake_sources import FakeServers  # noqa: E402
from fastapi import FastAPI  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import create_engine, text  # noqa: E402

from taxonomia.core.db import SessionLocal  # noqa: E402
from taxonomia.core.ratelimit import limiter  # noqa: E402
from taxonomia.core.security import hash_password  # noqa: E402
from taxonomia.main import app  # noqa: E402
from taxonomia.modules.accounts.models import User  # noqa: E402
from taxonomia.modules.sources import http as source_http  # noqa: E402

API_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = API_DIR.parents[1]
STRONG_PASSWORD = "Abysses-Taxon-2026!"

_TABLES = ["maintenance_entries", "test_campaigns", "components", "requirements", "health_acks", "health_alerts",
           "health_limits", "health_reports", "vehicle_media", "sample_events", "samples", "command_events",
           "commands", "telemetry", "mission_checks", "mission_events", "missions", "vehicles", "hypothesis_results",
           "hypotheses", "dossier_references", "dossier_events", "dossiers", "radar_candidates",
           "observation_events", "observations", "reference_sequences", "occurrences", "taxa", "stored_files",
           "source_cache", "source_calls", "runs", "audit_log", "refresh_tokens", "users"]


@pytest.fixture(scope="session", autouse=True)
def _schema():
    engine = create_engine(TEST_DB)
    with engine.begin() as conn:
        conn.execute(text("DROP SCHEMA public CASCADE"))
        conn.execute(text("CREATE SCHEMA public"))
    engine.dispose()
    cfg = Config(str(API_DIR / "alembic.ini"))
    cfg.set_main_option("script_location", str(API_DIR / "migrations"))
    command.upgrade(cfg, "head")
    yield


@pytest.fixture(autouse=True)
def _clean():
    with SessionLocal() as db:
        db.execute(text(f"TRUNCATE {', '.join(_TABLES)} CASCADE"))
        db.commit()
    limiter._mem.clear()
    yield


@pytest.fixture(autouse=True)
def fake_sources():
    """Toutes les requêtes vers WoRMS et OBIS vont au faux serveur ; aucun appel réseau."""
    servers = FakeServers()
    source_http.transport = __import__("httpx").MockTransport(servers.handler)
    source_http.throttle = False
    from taxonomia.modules.genetics import blast as blast_mod
    blast_mod.sleep = lambda s: None
    yield servers
    source_http.transport = None


@pytest.fixture
def client():
    # Monté sous /api comme en production : le cookie de session (path=/api/auth) est envoyé.
    root = FastAPI()
    root.mount("/api", app)
    with TestClient(root, base_url="http://testserver") as c:
        yield c


@pytest.fixture
def db():
    with SessionLocal() as s:
        yield s


def make_user(db, email="chercheur@example.org", role="chercheur", active=True) -> User:
    user = User(email=email, password_hash=hash_password(STRONG_PASSWORD), full_name="Test",
                role=role, is_active=active)
    db.add(user)
    db.commit()
    return user


def login(client, email, password=STRONG_PASSWORD) -> str:
    r = client.post("/api/auth/login", json={"email": email, "password": password})
    assert r.status_code == 200, r.text
    return r.json()["access_token"]


def auth(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}
