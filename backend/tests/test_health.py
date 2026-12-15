from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy import inspect

from app.db.models import Base
from app.db.session import make_engine
from app.main import app, create_app


def test_lifespan_applies_migrations_and_adopts_matching_legacy_schema(tmp_path: Path) -> None:
    database_url = f"sqlite+pysqlite:///{tmp_path / 'migrations.db'}"
    engine = make_engine(database_url)
    Base.metadata.create_all(engine)

    with TestClient(create_app(database_url)):
        tables = set(inspect(engine).get_table_names())

    assert "alembic_version" in tables
    assert set(Base.metadata.tables) <= tables


def test_health_reports_service_identity() -> None:
    client = TestClient(app)
    response = client.get("/api/v1/health")

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["service"] == "watttwin-backend"
    assert body["environment"] in {"development", "test", "production"}
    assert body["version"] == "0.1.0"


def test_openapi_is_served() -> None:
    client = TestClient(app)
    response = client.get("/openapi.json")

    assert response.status_code == 200
    assert response.json()["info"]["title"] == "wattwin_v_oip API"


def test_unknown_route_returns_404() -> None:
    client = TestClient(app)
    assert client.get("/api/v1/does-not-exist").status_code == 404
