"""Pruebas de aceptación de specs/003-incident-lifecycle-sla/spec.md."""

import json
import re

import pytest

from src.adapters.inbound.cli import app as cli_app

INCIDENTS_URL = "/api/v1/incidents"
PAYMENTS_OUTAGE = "HTTP 502 Bad Gateway en pasarela de pagos"
SLOW_DASHBOARD = "El dashboard de reportes tarda 5 segundos en cargar"
FRIDAY_17 = "2026-11-06T17:00:00"
MONDAY_09 = "2026-11-09T09:00:00"


def _create(client, **payload):
    return client.post(INCIDENTS_URL, json=payload)


def test_bdd_registro_inicial_sin_duplicados(client):
    response = _create(client, title="Caída de pagos", raw_text=PAYMENTS_OUTAGE)

    assert response.status_code == 201
    body = response.json()
    assert re.fullmatch(r"INC-[0-9A-F]{8}", body["incident_id"])
    assert body["status"] == "OPEN"
    assert body["severity"] == "P0"
    assert body["recommended_team"] == "Backend-Core"
    assert body["duplicate_group_key"] == "payments-gateway:http-502-outage"
    assert body["is_duplicate"] is False
    assert body["duplicate_of"] == []


def test_bdd_duplicado_abierto_ignora_resueltos(client):
    _create(client, incident_id="INC-3001", title="Caída anterior", raw_text=PAYMENTS_OUTAGE,
            status="RESOLVED", created_at="2026-11-09T07:00:00")
    _create(client, incident_id="INC-3002", title="Caída de pagos", raw_text=PAYMENTS_OUTAGE,
            created_at="2026-11-09T08:00:00")

    response = _create(client, incident_id="INC-3003", title="Otra vez pagos",
                       raw_text="Otra vez cayó la pasarela de cobros con tarjeta, error 502")

    assert response.status_code == 201
    body = response.json()
    assert body["is_duplicate"] is True
    assert body["duplicate_of"] == ["INC-3002"]


@pytest.mark.parametrize(
    "payload",
    [
        {"title": "   ", "raw_text": PAYMENTS_OUTAGE},
        {"title": "Caída de pagos", "raw_text": ""},
        {"title": "Caída de pagos", "raw_text": PAYMENTS_OUTAGE, "status": "CLOSED"},
    ],
)
def test_bdd_registro_con_datos_invalidos_devuelve_422(client, payload):
    assert _create(client, **payload).status_code == 422


def test_bdd_sla_p2_cruza_fin_de_semana(client):
    _create(client, incident_id="INC-3010", title="Dashboard lento", raw_text=SLOW_DASHBOARD,
            created_at=FRIDAY_17)

    response = client.get(f"{INCIDENTS_URL}/INC-3010/sla", params={"reference_time": MONDAY_09})

    assert response.status_code == 200
    body = response.json()
    assert body["severity"] == "P2"
    assert body["elapsed_minutes"] == 120
    assert body["allowed_minutes"] == 480
    assert body["remaining_minutes"] == 360
    assert body["is_breached"] is False
    assert body["requires_escalation"] is False


def test_bdd_sla_inexistente_404_y_referencia_anterior_422(client):
    missing = client.get(f"{INCIDENTS_URL}/INC-NOEXISTE/sla", params={"reference_time": MONDAY_09})
    assert missing.status_code == 404

    _create(client, incident_id="INC-3011", title="Dashboard lento", raw_text=SLOW_DASHBOARD,
            created_at=FRIDAY_17)
    before = client.get(
        f"{INCIDENTS_URL}/INC-3011/sla", params={"reference_time": "2026-11-06T16:00:00"}
    )
    assert before.status_code == 422


def test_sla_con_zona_horaria_se_normaliza_a_hora_del_negocio(client):
    _create(client, incident_id="INC-3012", title="Dashboard lento", raw_text=SLOW_DASHBOARD,
            created_at=FRIDAY_17)

    # 14:00Z = 09:00 en Colombia (UTC-5): mismo resultado que el escenario de referencia.
    response = client.get(
        f"{INCIDENTS_URL}/INC-3012/sla", params={"reference_time": "2026-11-09T14:00:00Z"}
    )

    assert response.status_code == 200
    assert response.json()["elapsed_minutes"] == 120


def test_bdd_cli_create_y_sla_entregan_el_mismo_resultado(runner, cli_database_url):
    created = runner.invoke(cli_app, [
        "create", "--incident-id", "INC-3100", "--title", "Dashboard lento",
        "--raw-text", SLOW_DASHBOARD, "--created-at", FRIDAY_17,
    ])
    assert created.exit_code == 0
    created_body = json.loads(created.stdout)
    assert created_body["severity"] == "P2"
    assert created_body["is_duplicate"] is False

    audited = runner.invoke(cli_app, [
        "sla", "--incident-id", "INC-3100", "--reference-time", MONDAY_09,
    ])
    assert audited.exit_code == 0
    sla_body = json.loads(audited.stdout)
    assert sla_body["elapsed_minutes"] == 120
    assert sla_body["remaining_minutes"] == 360


def test_bdd_cli_errores_salen_con_codigo_1(runner, cli_database_url):
    empty_title = runner.invoke(cli_app, ["create", "--title", " ", "--raw-text", SLOW_DASHBOARD])
    missing = runner.invoke(cli_app, ["sla", "--incident-id", "INC-NOEXISTE"])

    assert empty_title.exit_code == 1
    assert missing.exit_code == 1
