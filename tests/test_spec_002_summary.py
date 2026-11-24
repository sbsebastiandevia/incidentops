"""Pruebas de aceptación de specs/002-active-incidents-summary/spec.md."""

import json
from datetime import datetime

from src.adapters.inbound.cli import app as cli_app
from src.adapters.outbound.factory import create_repository
from src.adapters.outbound.sqlite_repository import SQLiteIncidentRepository
from src.application.ports import IncidentRepositoryPort
from src.domain.models import Incident

SUMMARY_URL = "/api/v1/incidents/summary"
REFERENCE = "2026-11-09T10:00:00"


def _seed(repository) -> None:
    repository.save_incident(Incident(
        "INC-2001", "Pasarela de pagos caída", "payments-gateway", "P0", "OPEN",
        datetime(2026, 11, 9, 8, 0),
    ))
    repository.save_incident(Incident(
        "INC-2002", "Reportes lentos", "reporting-api", "P2", "IN_PROGRESS",
        datetime(2026, 11, 9, 9, 0),
    ))
    repository.save_incident(Incident(
        "INC-2003", "Certificado renovado", "infra-certificates", "P3", "RESOLVED",
        datetime(2026, 11, 9, 7, 0), resolved_at=datetime(2026, 11, 9, 8, 30),
    ))


def test_bdd_resumen_global_excluye_resueltos(client, repository):
    _seed(repository)

    response = client.get(SUMMARY_URL, params={"reference_time": REFERENCE})

    assert response.status_code == 200
    body = response.json()
    assert body["total_active"] == 2
    assert body["breached_count"] == 1
    ids = [item["incident_id"] for item in body["incidents"]]
    assert ids == ["INC-2001", "INC-2002"]
    payments = body["incidents"][0]
    assert payments["elapsed_minutes"] == 120
    assert payments["is_breached"] is True
    assert payments["requires_escalation"] is True


def test_bdd_resumen_filtrado_por_componente(client, repository):
    _seed(repository)

    response = client.get(
        SUMMARY_URL, params={"component": "reporting-api", "reference_time": REFERENCE}
    )

    assert response.status_code == 200
    body = response.json()
    assert body["total_active"] == 1
    assert body["breached_count"] == 0
    item = body["incidents"][0]
    assert item["incident_id"] == "INC-2002"
    assert item["title"] == "Reportes lentos"
    assert item["severity"] == "P2"
    assert item["status"] == "IN_PROGRESS"
    assert item["elapsed_minutes"] == 60
    assert item["requires_escalation"] is False


def test_bdd_resumen_vacio_devuelve_ceros(client, repository):
    _seed(repository)

    response = client.get(SUMMARY_URL, params={"component": "frontend-ui", "reference_time": REFERENCE})

    assert response.status_code == 200
    body = response.json()
    assert body["total_active"] == 0
    assert body["breached_count"] == 0
    assert body["incidents"] == []


def test_bdd_cli_summary_devuelve_los_mismos_totales(runner, cli_database_url):
    _seed(create_repository(cli_database_url))

    result = runner.invoke(cli_app, ["summary", "--reference-time", REFERENCE])

    assert result.exit_code == 0
    body = json.loads(result.stdout)
    assert body["total_active"] == 2
    assert body["breached_count"] == 1


def test_bdd_cli_summary_con_fecha_invalida_sale_con_codigo_1(runner, cli_database_url):
    result = runner.invoke(cli_app, ["summary", "--reference-time", "ayer"])

    assert result.exit_code == 1


def test_sqlite_cumple_incident_repository_port():
    assert isinstance(SQLiteIncidentRepository(), IncidentRepositoryPort)
