"""Pruebas de aceptación de specs/001-triage-endpoint-manual.md."""

import json

import pytest

from src.adapters.inbound.cli import app as cli_app

TRIAGE_URL = "/api/v1/incidents/triage"
PAYMENTS_OUTAGE = "HTTP 502 Bad Gateway en pasarela de pagos"


def test_bdd_caida_pasarela_de_pagos_es_p0(client):
    response = client.post(TRIAGE_URL, json={"incident_id": "INC-1001", "raw_text": PAYMENTS_OUTAGE})

    assert response.status_code == 200
    body = response.json()
    assert body["severity"] == "P0"
    assert body["component"] == "payments-gateway"
    assert body["recommended_team"] == "Backend-Core"
    assert body["duplicate_group_key"] == "payments-gateway:http-502-outage"


def test_bdd_cuenta_bloqueada_con_hoy_no_sube_a_p0(client):
    raw_text = "Mi cuenta quedó bloqueada después de tres intentos y necesito ingresar hoy mismo."

    response = client.post(TRIAGE_URL, json={"incident_id": "INC-1002", "raw_text": raw_text})

    assert response.status_code == 200
    body = response.json()
    assert body["severity"] == "P2"
    assert body["recommended_team"] == "Security-IAM"


@pytest.mark.parametrize(
    "payload",
    [
        {"incident_id": "INC-1003", "raw_text": "   "},
        {"incident_id": "", "raw_text": PAYMENTS_OUTAGE},
        {"incident_id": "   ", "raw_text": PAYMENTS_OUTAGE},
    ],
)
def test_bdd_entradas_vacias_devuelven_422(client, payload):
    response = client.post(TRIAGE_URL, json=payload)

    assert response.status_code == 422


def test_bdd_cli_triage_entrega_el_mismo_resultado(runner):
    result = runner.invoke(
        cli_app, ["triage", "--incident-id", "INC-1001", "--raw-text", PAYMENTS_OUTAGE]
    )

    assert result.exit_code == 0
    body = json.loads(result.stdout)
    assert body["severity"] == "P0"
    assert body["recommended_team"] == "Backend-Core"


def test_bdd_cli_triage_con_texto_vacio_sale_con_codigo_1(runner):
    result = runner.invoke(cli_app, ["triage", "--incident-id", "INC-1001", "--raw-text", "  "])

    assert result.exit_code == 1
