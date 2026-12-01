"""Pruebas de aceptación de specs/005-langgraph-triage-agent/spec.md (100 % offline)."""

import json
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from mcp.server.mcpserver.exceptions import ToolError

from src.adapters.inbound import cli as cli_module
from src.adapters.inbound import mcp_server
from src.adapters.inbound.api.app import create_app
from src.adapters.inbound.cli import app as cli_app
from src.adapters.outbound.factory import create_incident_service
from src.adapters.outbound.langgraph_duplicate_detector import HeuristicDuplicateDetector
from src.adapters.outbound.langgraph_triage_agent import (
    LangGraphTriageAgent,
    RuleBasedTriageClassifier,
)
from src.application.ports import TriageClassifierPort
from src.application.services import IncidentService, ValidationError
from tests.fakes import FakeStructuredLLM, InMemorySemanticStore, failing

CHECKOUT_CAIDO = ("Los usuarios no logran finalizar compras con tarjeta en el checkout de la "
                  "tienda web; toda la facturación está caída desde hace 15 minutos.")
COBRO_CARRITO = "Sigue fallando el cobro en carrito para clientes retail, mismo síntoma en checkout."
PAGOS_502 = "HTTP 502 Bad Gateway en pasarela de pagos"


def decision(severity="P0", component="payments-gateway", team="Backend-Core",
             symptom="http-502-outage", rationale="Caída total de cobros con tarjeta."):
    return SimpleNamespace(severity=severity, component=component, recommended_team=team,
                           symptom=symptom, rationale=rationale)


def _agent_service(repository, model, store=None):
    store = store if store is not None else InMemorySemanticStore()
    agent = LangGraphTriageAgent(model, semantic_store=store)
    service = IncidentService(
        repository,
        semantic_store=store,
        duplicate_detector=HeuristicDuplicateDetector(repository),
        triage_classifier=agent,
    )
    return service, store


# Escenario 1 -----------------------------------------------------------------

def test_bdd_agente_clasifica_reporte_parafraseado_sin_palabras_clave(repository):
    model = FakeStructuredLLM(lambda prompt: decision())
    service, _ = _agent_service(repository, model)

    result = service.triage_incident("INC-5101", CHECKOUT_CAIDO)

    assert (result.severity, result.component, result.recommended_team) == (
        "P0", "payments-gateway", "Backend-Core")
    assert result.duplicate_group_key == "payments-gateway:http-502-outage"
    assert result.strategy == "langgraph_agent"
    assert "Caída total" in result.rationale
    prompt = model.prompts[0]
    assert CHECKOUT_CAIDO in prompt and "Security-IAM" in prompt
    assert "payments-gateway:http-502-outage" in prompt  # catálogo de las reglas


# Escenario 2 -----------------------------------------------------------------

def test_bdd_agente_consulta_incidentes_similares_abiertos_y_resueltos(repository):
    model = FakeStructuredLLM(lambda prompt: decision())
    service, store = _agent_service(repository, model)
    store.index_incident("INC-5001", "Caída de pagos", PAGOS_502, "payments-gateway", "OPEN")
    store.index_incident("INC-5002", "Cobros con tarjeta caídos", "No pasan los cobros con tarjeta",
                         "payments-gateway", "RESOLVED")
    store.index_incident("INC-5004", "Checkout sin pagos", "El checkout no cobra", "payments-gateway",
                         "OPEN")
    store.index_incident("INC-5005", "Pasarela intermitente", "La pasarela de pagos falla",
                         "payments-gateway", "OPEN")
    store.index_incident("INC-5003", "Redis sin memoria", "Redis rechaza tokens de sesión",
                         "sessions-cache", "OPEN")

    result = service.triage_incident("INC-5100", COBRO_CARRITO)

    assert result.similar_incident_ids == ("INC-5001", "INC-5002", "INC-5004")  # máximo 3
    assert "INC-5003" not in result.similar_incident_ids
    assert result.component == "payments-gateway"
    assert result.duplicate_group_key == "payments-gateway:http-502-outage"
    assert result.strategy == "langgraph_agent"
    assert store.searches[-1] == {"query": COBRO_CARRITO, "limit": 3, "only_open": False,
                                  "exclude": "INC-5100", "min": 0.45}
    assert "INC-5002" in model.prompts[0]  # el historial llega al modelo como contexto


def test_agente_clasifica_igual_si_la_busqueda_semantica_falla(repository):
    model = FakeStructuredLLM(lambda prompt: decision())
    service, _ = _agent_service(repository, model, InMemorySemanticStore(fail_on_search=True))

    result = service.triage_incident("INC-5102", CHECKOUT_CAIDO)

    assert result.strategy == "langgraph_agent"
    assert result.similar_incident_ids == ()
    assert "(sin incidentes similares)" in model.prompts[0]


# Escenario 3 -----------------------------------------------------------------

@pytest.mark.parametrize("model", [
    FakeStructuredLLM(failing(RuntimeError("503 UNAVAILABLE"))),
    FakeStructuredLLM(failing(TimeoutError("deadline exceeded"))),
    FakeStructuredLLM(lambda prompt: decision(severity="P9")),
    FakeStructuredLLM(lambda prompt: decision(team="Equipo-Inventado")),
    FakeStructuredLLM(lambda prompt: decision(component="Payments Gateway!!")),
    None,  # sin GEMINI_API_KEY
], ids=["error", "timeout", "severidad-invalida", "equipo-invalido", "componente-invalido",
        "sin-clave"])
def test_bdd_respaldo_determinista_ante_fallo_o_sin_credenciales(repository, model):
    service, _ = _agent_service(repository, model)

    result = service.triage_incident("INC-5103", PAGOS_502)

    assert (result.severity, result.recommended_team) == ("P0", "Backend-Core")
    assert result.duplicate_group_key == "payments-gateway:http-502-outage"
    assert result.strategy == "heuristic_fallback"


def test_bdd_sin_gemini_api_key_la_factory_responde_con_respaldo():
    service = create_incident_service("sqlite:///:memory:", env={"GEMINI_API_KEY": ""})

    result = service.triage_incident("INC-5104", PAGOS_502)

    assert isinstance(service._triage_classifier, RuleBasedTriageClassifier)
    assert result.strategy == "heuristic_fallback" and result.severity == "P0"


def test_factory_con_clave_inyecta_el_agente_de_triaje():
    service = create_incident_service("sqlite:///:memory:", env={"GEMINI_API_KEY": "clave-prueba"})

    assert isinstance(service._triage_classifier, LangGraphTriageAgent)
    assert isinstance(service._triage_classifier, TriageClassifierPort)


# Escenario 4 -----------------------------------------------------------------

@pytest.mark.parametrize("incident_id, raw_text", [("INC-5105", "   "), ("", CHECKOUT_CAIDO)])
def test_bdd_entradas_vacias_se_rechazan_antes_del_agente(repository, incident_id, raw_text):
    model = FakeStructuredLLM(lambda prompt: decision())
    service, store = _agent_service(repository, model)

    with pytest.raises(ValidationError):
        service.triage_incident(incident_id, raw_text)
    with pytest.raises(ValidationError):
        service.create_incident(title=" ", raw_text=CHECKOUT_CAIDO, incident_id="INC-5106")

    assert model.calls == 0
    assert store.searches == [] and store.records == {}
    assert repository.get_incident("INC-5106") is None


def test_bdd_entradas_vacias_en_rest_cli_y_mcp(repository, monkeypatch, runner):
    model = FakeStructuredLLM(lambda prompt: decision())
    service, _ = _agent_service(repository, model)
    monkeypatch.setattr(cli_module, "_service", lambda: service)
    mcp_server.set_service(service)
    try:
        api = TestClient(create_app(service))
        assert api.post("/api/v1/incidents/triage",
                        json={"incident_id": "INC-1", "raw_text": "  "}).status_code == 422
        assert runner.invoke(cli_app, ["triage", "--incident-id", "INC-1",
                                       "--raw-text", "  "]).exit_code == 1
        with pytest.raises(ToolError, match=r"\[422\]"):
            mcp_server.triage_incident("INC-1", "  ")
        assert model.calls == 0
    finally:
        mcp_server.set_service(None)


# Escenario 5 -----------------------------------------------------------------

def test_bdd_paridad_rest_cli_y_mcp_exponen_strategy_y_similares(repository, monkeypatch, runner):
    model = FakeStructuredLLM(lambda prompt: decision())
    service, store = _agent_service(repository, model)
    store.index_incident("INC-5001", "Caída de pagos", PAGOS_502, "payments-gateway", "OPEN")
    monkeypatch.setattr(cli_module, "_service", lambda: service)
    mcp_server.set_service(service)
    try:
        rest = TestClient(create_app(service)).post(
            "/api/v1/incidents/triage", json={"incident_id": "INC-5200", "raw_text": CHECKOUT_CAIDO}
        ).json()
        cli_out = runner.invoke(cli_app, ["triage", "--incident-id", "INC-5200",
                                          "--raw-text", CHECKOUT_CAIDO])
        cli = json.loads(cli_out.stdout)
        mcp_triage = mcp_server.triage_incident("INC-5200", CHECKOUT_CAIDO)
        mcp_create = mcp_server.create_incident(title="Checkout caído", raw_text=CHECKOUT_CAIDO,
                                                incident_id="INC-5201")
    finally:
        mcp_server.set_service(None)

    for triage in (rest, cli, mcp_triage):
        assert (triage["severity"], triage["recommended_team"]) == ("P0", "Backend-Core")
        assert triage["strategy"] == "langgraph_agent"
        assert triage["similar_incident_ids"] == ["INC-5001"]
    assert mcp_create["severity"] == "P0"
    assert mcp_create["triage_strategy"] == "langgraph_agent"
    assert mcp_create["similar_incident_ids"] == ["INC-5001"]
    assert "INC-5201" in store.records  # registrado e indexado para futuras consultas


def test_rest_create_incident_expone_triage_strategy(repository):
    service, _ = _agent_service(repository, FakeStructuredLLM(lambda prompt: decision()))

    body = TestClient(create_app(service)).post(
        "/api/v1/incidents", json={"title": "Checkout caído", "raw_text": CHECKOUT_CAIDO}
    ).json()

    assert body["triage_strategy"] == "langgraph_agent"
    assert body["similar_incident_ids"] == []


# Compatibilidad ----------------------------------------------------------------

def test_sin_clasificador_inyectado_se_conserva_el_contrato_anterior(repository):
    result = IncidentService(repository).triage_incident("INC-1001", PAGOS_502)

    assert result.strategy == "heuristic"
    assert result.similar_incident_ids == ()
    assert result.duplicate_group_key == "payments-gateway:http-502-outage"
