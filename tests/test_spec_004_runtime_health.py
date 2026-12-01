"""Pruebas de aceptación de specs/004-postgres-container-runtime/spec.md.

La suite corre sin Docker. La prueba contra PostgreSQL real solo se ejecuta si existe
TEST_POSTGRES_URL (por ejemplo, con `docker compose up db` y el puerto publicado).
"""

import json
import os
from datetime import datetime
from pathlib import Path
from typing import List, Optional

import pytest
from fastapi.testclient import TestClient

from src.adapters.inbound.api.app import create_app
from src.adapters.inbound.cli import app as cli_app
from src.adapters.outbound.factory import create_repository
from src.adapters.outbound.postgres_repository import PostgresIncidentRepository
from src.adapters.outbound.sqlite_repository import SQLiteIncidentRepository
from src.application.ports import IncidentRepositoryPort
from src.application.services import IncidentService
from src.domain.models import Incident

ROOT = Path(__file__).resolve().parent.parent
UNREACHABLE_POSTGRES = "postgresql://incidentops:incidentops@127.0.0.1:1/incidentops"


class UnavailableRepository:
    """Doble de prueba: cumple el puerto pero la base 'no responde'."""

    def save_incident(self, incident: Incident) -> None:
        raise ConnectionError("db caída")

    def get_incident(self, incident_id: str) -> Optional[Incident]:
        raise ConnectionError("db caída")

    def find_open_duplicates(self, duplicate_group_key: str, exclude_incident_id: str) -> List[Incident]:
        raise ConnectionError("db caída")

    def list_active_incidents(self, component: Optional[str] = None) -> List[Incident]:
        raise ConnectionError("db caída")

    def check_health(self) -> bool:
        return False


# Escenario 1 -----------------------------------------------------------------

def test_bdd_health_con_base_disponible_responde_ok(client):
    response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok", "database": "connected"}


def test_bdd_cli_health_con_base_disponible_sale_con_codigo_0(runner, monkeypatch):
    monkeypatch.delenv("DATABASE_URL", raising=False)

    result = runner.invoke(cli_app, ["health"])

    assert result.exit_code == 0
    assert json.loads(result.stdout) == {"status": "ok", "database": "connected"}


# Escenario 2 -----------------------------------------------------------------

def test_bdd_health_con_base_caida_responde_503():
    repository = UnavailableRepository()
    assert isinstance(repository, IncidentRepositoryPort)
    client = TestClient(create_app(IncidentService(repository)))

    response = client.get("/health")

    assert response.status_code == 503
    assert response.json() == {"status": "error", "database": "unavailable"}


def test_bdd_cli_health_con_postgres_inalcanzable_sale_con_codigo_1(runner, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", UNREACHABLE_POSTGRES)

    result = runner.invoke(cli_app, ["health"])

    assert result.exit_code == 1
    assert json.loads(result.stdout) == {"status": "error", "database": "unavailable"}


# Escenario 3 -----------------------------------------------------------------

@pytest.mark.parametrize(
    "url, expected",
    [
        ("postgresql://incidentops:secreto@db:5432/incidentops", PostgresIncidentRepository),
        ("postgres://incidentops:secreto@db:5432/incidentops", PostgresIncidentRepository),
        ("sqlite:///:memory:", SQLiteIncidentRepository),
        (None, SQLiteIncidentRepository),
        ("", SQLiteIncidentRepository),
    ],
)
def test_bdd_database_url_elige_el_adaptador(url, expected):
    repository = create_repository(url)

    assert isinstance(repository, expected)
    assert isinstance(repository, IncidentRepositoryPort)


def test_bdd_sqlite_en_archivo_por_database_url(tmp_path):
    url = f"sqlite:///{(tmp_path / 'local.db').as_posix()}"

    repository = create_repository(url)

    assert isinstance(repository, SQLiteIncidentRepository)
    assert repository.check_health() is True
    assert (tmp_path / "local.db").exists()


def test_database_url_no_soportada_falla_con_mensaje_claro():
    with pytest.raises(ValueError, match="postgresql://"):
        create_repository("mysql://root@localhost/incidentops")


def test_crear_repositorio_postgres_no_se_conecta_hasta_usarlo():
    repository = create_repository(UNREACHABLE_POSTGRES)

    assert isinstance(repository, PostgresIncidentRepository)
    assert repository.check_health() is False


# Escenario 4 -----------------------------------------------------------------

def test_bdd_archivos_de_contenedores_definen_db_y_api():
    dockerfile = (ROOT / "Dockerfile").read_text(encoding="utf-8")
    dockerignore = (ROOT / ".dockerignore").read_text(encoding="utf-8").splitlines()
    compose = (ROOT / "docker-compose.yml").read_text(encoding="utf-8")

    assert dockerfile.startswith("#") and "FROM python:3.12-slim" in dockerfile
    assert "ghcr.io/astral-sh/uv" in dockerfile
    assert "uv sync --frozen --no-dev" in dockerfile
    assert "\nUSER " in dockerfile
    for excluded in (".git", ".venv", "__pycache__", "*.db", ".env", "tests", "specs"):
        assert excluded in dockerignore

    # Semana 3: la imagen evolucionó de postgres:16-alpine a PostgreSQL 16 + pgvector.
    assert "image: pgvector/pgvector:pg16" in compose
    assert "pg_isready" in compose
    assert "pgdata:/var/lib/postgresql/data" in compose
    assert "DATABASE_URL: postgresql://" in compose and "@db:5432/" in compose
    assert "condition: service_healthy" in compose
    assert "http://localhost:8000/health" in compose


# Integración opcional contra PostgreSQL real ------------------------------------

@pytest.mark.skipif(not os.environ.get("TEST_POSTGRES_URL"), reason="requiere TEST_POSTGRES_URL")
def test_postgres_real_mismo_comportamiento_que_sqlite():
    import psycopg

    url = os.environ["TEST_POSTGRES_URL"]
    repository = create_repository(url)
    assert repository.check_health() is True
    repository.list_active_incidents()  # crea el esquema
    with psycopg.connect(url) as conn:
        conn.execute("DELETE FROM incidents WHERE incident_id LIKE 'INC-PG%'")

    service = IncidentService(repository)
    service.create_incident("Pagos", "HTTP 502 Bad Gateway en pasarela de pagos",
                            incident_id="INC-PG1", created_at=datetime(2026, 11, 9, 8, 0))
    second = service.create_incident("Pagos otra vez", "Error 502 en pasarela de cobros",
                                     incident_id="INC-PG2", created_at=datetime(2026, 11, 9, 8, 30))
    service.create_incident("Dashboard lento", "El dashboard de reportes tarda 5 segundos",
                            incident_id="INC-PG3", created_at=datetime(2026, 11, 6, 17, 0))

    assert second.duplicate_of == ["INC-PG1"]
    sla = service.evaluate_incident_sla("INC-PG3", datetime(2026, 11, 9, 9, 0))
    assert (sla.elapsed_minutes, sla.remaining_minutes) == (120, 360)
    summary = service.get_active_incidents_summary("payments-gateway", datetime(2026, 11, 9, 10, 0))
    assert [i.incident_id for i in summary.incidents if i.incident_id.startswith("INC-PG")] == [
        "INC-PG1", "INC-PG2"]
