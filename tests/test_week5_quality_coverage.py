"""Semana 5: casos borde del núcleo (dominio + aplicación) que faltaban en la cobertura."""

from datetime import datetime

import pytest

from src.adapters.outbound.factory import create_repository
from src.application.services import (
    IncidentNotFoundError,
    IncidentService,
    SemanticSearchUnavailableError,
    ValidationError,
)
from src.domain.models import Incident
from src.domain.sla_calculator import evaluate_sla_status
from src.domain.triage_rules import classify_incident_report


def _incident(sev, created, status="OPEN"):
    return Incident("INC-X", "t", "c", sev, status, created)


def test_p0_cuenta_24x7_incluso_de_noche():
    # 60 min de SLA: creado a las 23:30, a las 00:45 ya incumplió aunque sea de noche.
    ev = evaluate_sla_status(_incident("P0", datetime(2026, 12, 4, 23, 30)),
                             datetime(2026, 12, 5, 0, 45))
    assert ev.is_breached and ev.elapsed_minutes == 75


def test_p2_no_cuenta_el_fin_de_semana():
    # viernes 17:00 -> lunes 09:00 son solo 2 horas hábiles
    ev = evaluate_sla_status(_incident("P2", datetime(2026, 12, 4, 17, 0)),
                             datetime(2026, 12, 7, 9, 0))
    assert ev.elapsed_minutes == 120 and not ev.is_breached


def test_referencia_anterior_a_la_creacion_es_error():
    with pytest.raises(ValueError):
        evaluate_sla_status(_incident("P1", datetime(2026, 12, 4, 10)), datetime(2026, 12, 4, 9))


@pytest.mark.parametrize("text,sev,team", [
    ("HTTP 502 Bad Gateway en la pasarela de pagos", "P0", "Backend-Core"),
    ("Mi cuenta quedó bloqueada, la necesito hoy", "P2", "Security-IAM"),
    ("El certificado TLS de staging vence en 14 días", "P3", "Platform-SRE"),
    ("algo raro que ninguna regla conoce", "P3", "Backend-Core"),
])
def test_reglas_de_triaje(text, sev, team):
    r = classify_incident_report("INC-1", text)
    assert (r.severity, r.recommended_team) == (sev, team)


def test_servicio_errores_esperados():
    service = IncidentService(create_repository("sqlite:///:memory:"))
    with pytest.raises(ValidationError):
        service.create_incident("titulo", "texto", status="CERRADO")
    with pytest.raises(IncidentNotFoundError):
        service.evaluate_incident_sla("INC-NO-EXISTE")
    with pytest.raises(ValidationError):
        service.search_similar_incidents("pagos", limit=0)
    with pytest.raises(SemanticSearchUnavailableError):
        service.search_similar_incidents("pagos")
    with pytest.raises(RuntimeError):
        IncidentService().create_incident("t", "x")


def test_crear_dos_veces_el_mismo_problema_marca_duplicado():
    service = IncidentService(create_repository("sqlite:///:memory:"))
    service.create_incident("502", "HTTP 502 en pasarela de pagos", incident_id="INC-A")
    second = service.create_incident("502 otra vez", "HTTP 502 en pasarela de pagos",
                                     incident_id="INC-B")
    assert second.is_duplicate and second.duplicate_of == ["INC-A"]
