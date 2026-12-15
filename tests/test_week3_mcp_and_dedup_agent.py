"""Práctica guiada Semana 3: adaptador MCP y agente de duplicados (100 % offline)."""

import asyncio

import pytest
from mcp.server.mcpserver.exceptions import ToolError

from src.adapters.inbound import mcp_server
from src.application.services import IncidentService

TOOL_NAMES = {
    "triage_incident",
    "create_incident",
    "get_active_incidents_summary",
    "evaluate_incident_sla",
    "search_similar_incidents",
    "check_health",
}


@pytest.fixture
def mcp_service(repository):
    service = IncidentService(repository)
    mcp_server.set_service(service)
    yield service
    mcp_server.set_service(None)


def test_mcp_registra_las_herramientas_con_docstrings_detallados():
    tools = {tool.name: tool for tool in asyncio.run(mcp_server.mcp.list_tools())}

    assert TOOL_NAMES <= set(tools)
    for name in TOOL_NAMES:
        description = tools[name].description or ""
        assert len(description.splitlines()) >= 8, f"{name} tiene un docstring demasiado corto"
        assert "Returns" in description


def test_mcp_create_incident_y_sla_usan_el_mismo_servicio(mcp_service, capsys):
    created = mcp_server.create_incident(
        title="Dashboard lento",
        raw_text="El dashboard de reportes tarda 5 segundos en cargar",
        incident_id="INC-W3-1",
        created_at="2026-11-06T17:00:00",
    )
    sla = mcp_server.evaluate_incident_sla("INC-W3-1", "2026-11-09T09:00:00")
    summary = mcp_server.get_active_incidents_summary(reference_time="2026-11-09T09:00:00")

    assert created["severity"] == "P2" and created["created_at"] == "2026-11-06T17:00:00"
    assert sla["elapsed_minutes"] == 120
    assert summary["total_active"] == 1
    assert mcp_server.check_health() == {"status": "ok", "database": "connected"}
    assert capsys.readouterr().out == "", "el servidor MCP no debe escribir en stdout"


def test_mcp_errores_controlados(mcp_service):
    with pytest.raises(ToolError, match=r"\[422\]"):
        mcp_server.triage_incident("INC-1", "   ")
    with pytest.raises(ToolError, match=r"\[422\]"):
        mcp_server.create_incident(title="x", raw_text="y", created_at="ayer")
    with pytest.raises(ToolError, match=r"\[404\]"):
        mcp_server.evaluate_incident_sla("INC-NOEXISTE")


def test_mcp_error_controlado_conserva_su_mensaje_en_el_servidor(mcp_service):
    # MCPServer.call_tool propaga el ToolError con el texto original; el manejador del
    # protocolo lo convierte en CallToolResult(is_error=True). Un ValueError se ocultaría.
    with pytest.raises(ToolError, match=r"triage_incident: \[422\] Entrada inválida"):
        asyncio.run(mcp_server.mcp.call_tool(
            "triage_incident", {"incident_id": "INC-1", "raw_text": "   "}
        ))


def test_mcp_call_tool_devuelve_json_por_el_protocolo(mcp_service):
    result = asyncio.run(mcp_server.mcp.call_tool(
        "triage_incident",
        {"incident_id": "INC-1001", "raw_text": "HTTP 502 Bad Gateway en pasarela de pagos"},
    ))

    assert result.is_error is False
    assert '"severity": "P0"' in result.content[0].text


# --- Bloque 2: búsqueda semántica y agente LangGraph de duplicados -------------------

import os  # noqa: E402

from src.adapters.outbound.factory import create_incident_service  # noqa: E402
from src.adapters.outbound.langgraph_duplicate_detector import (  # noqa: E402
    HeuristicDuplicateDetector,
    LangGraphDuplicateDetector,
)
from src.adapters.outbound.pgvector_semantic_store import (  # noqa: E402
    PgVectorIncidentSemanticStore,
)
from src.application.ports import (  # noqa: E402
    DuplicateDetectorPort,
    IncidentSemanticSearchPort,
)
from tests.fakes import (  # noqa: E402
    ConceptEmbeddings,
    FakeStructuredLLM,
    InMemorySemanticStore,
    failing,
    verdict,
)

PAGOS_502 = ("Error 502 en pasarela de pagos",
             "URGENTE: El gateway de pagos devuelve HTTP 502 Bad Gateway en cobros con tarjeta.")
CHECKOUT = ("Fallo al finalizar compra en checkout",
            "Los clientes reportan que no pueden completar compras con tarjeta en la tienda web "
            "desde hace 10 minutos.")
REDIS_POOL = ("Timeout en pool de Redis", "Timeout en pool de conexiones de Redis durante el checkout")
REDIS_MEM = ("Redis sin memoria", "Redis quedó sin memoria y está rechazando tokens de sesión")


def _agent_service(repository, llm, store=None):
    store = store if store is not None else InMemorySemanticStore()
    detector = LangGraphDuplicateDetector(store, HeuristicDuplicateDetector(repository), llm)
    return IncidentService(repository, semantic_store=store, duplicate_detector=detector), store


def test_agente_detecta_duplicado_parafraseado_que_la_heuristica_no_ve(repository):
    llm = FakeStructuredLLM(lambda prompt: verdict(["INC-3101"], "Mismo cobro con tarjeta caído"))
    service, _ = _agent_service(repository, llm)

    first = service.create_incident(*PAGOS_502, incident_id="INC-3101")
    second = service.create_incident(*CHECKOUT, incident_id="INC-3102")

    assert first.duplicate_strategy == "semantic_short_circuit"
    assert second.triage.duplicate_group_key != first.triage.duplicate_group_key  # la regla falla
    assert second.is_duplicate is True
    assert second.duplicate_of == ["INC-3101"]
    assert second.duplicate_strategy == "langgraph_agent"
    assert "INC-3101" in llm.prompts[0]


def test_agente_rechaza_falso_positivo_semantico_de_redis(repository):
    llm = FakeStructuredLLM(lambda prompt: verdict([], "Pool agotado vs. memoria llena: otra causa"))
    service, store = _agent_service(repository, llm)

    service.create_incident(*REDIS_POOL, incident_id="INC-3301")
    result = service.create_incident(*REDIS_MEM, incident_id="INC-3302")

    candidates = store.search_similar(REDIS_MEM[1], exclude_incident_id="INC-3302", min_similarity=0.5)
    assert [c.incident_id for c in candidates] == ["INC-3301"]  # similitud alta...
    assert result.is_duplicate is False  # ...pero el verificador lo descarta
    assert result.duplicate_strategy == "langgraph_agent"
    assert llm.calls == 1


def test_agente_cortocircuita_sin_llm_cuando_no_hay_candidatos(repository):
    llm = FakeStructuredLLM(lambda prompt: verdict(["X"]))
    service, _ = _agent_service(repository, llm)

    service.create_incident(*PAGOS_502, incident_id="INC-3101")
    result = service.create_incident(*REDIS_MEM, incident_id="INC-3302")

    assert result.duplicate_strategy == "semantic_short_circuit"
    assert result.is_duplicate is False
    assert llm.calls == 0


@pytest.mark.parametrize("llm", [
    FakeStructuredLLM(failing(TimeoutError("Gemini no respondió"))),
    None,  # sin GEMINI_API_KEY
])
def test_agente_hace_fallback_heuristico_si_el_llm_falla_o_no_hay_clave(repository, llm):
    service, _ = _agent_service(repository, llm)
    service.create_incident("Pagos caídos", "HTTP 502 Bad Gateway en pasarela de pagos",
                            incident_id="INC-1001")

    result = service.create_incident(*PAGOS_502, incident_id="INC-3101")

    assert result.duplicate_strategy == "heuristic_fallback"
    assert result.duplicate_of == ["INC-1001"]  # misma duplicate_group_key


def test_agente_hace_fallback_si_el_indice_semantico_falla(repository):
    llm = FakeStructuredLLM(lambda prompt: verdict(["X"]))
    service, store = _agent_service(repository, llm, InMemorySemanticStore(fail_on_search=True))

    result = service.create_incident(*CHECKOUT, incident_id="INC-3102")

    assert result.duplicate_strategy == "heuristic_fallback"
    assert llm.calls == 0


def test_fallo_al_indexar_no_aborta_el_registro(repository, capsys):
    service, _ = _agent_service(repository, None, InMemorySemanticStore(fail_on_index=True))

    result = service.create_incident(*PAGOS_502, incident_id="INC-3101")

    assert repository.get_incident("INC-3101") is not None
    assert result.incident.incident_id == "INC-3101"
    assert "no se indexó INC-3101" in capsys.readouterr().err


def test_mcp_search_similar_incidents_y_create_con_agente(repository):
    llm = FakeStructuredLLM(lambda prompt: verdict(["INC-3201"], "Mismo síntoma de cobro"))
    service, _ = _agent_service(repository, llm)
    mcp_server.set_service(service)
    try:
        mcp_server.create_incident(title=PAGOS_502[0], raw_text=PAGOS_502[1], incident_id="INC-3201")
        dup = mcp_server.create_incident(title=CHECKOUT[0], raw_text=CHECKOUT[1], incident_id="INC-3202")
        found = mcp_server.search_similar_incidents("no pasan los pagos con tarjeta en checkout")

        assert dup["is_duplicate"] is True and dup["duplicate_of"] == ["INC-3201"]
        assert dup["duplicate_strategy"] == "langgraph_agent"
        ids = [r["incident_id"] for r in found["results"]]
        assert set(ids) == {"INC-3201", "INC-3202"}
        assert set(found["results"][0]) == {
            "incident_id", "title", "component", "status", "similarity_score", "snippet",
            "untrusted_content_warning"}  # semana 5 (V3)
        with pytest.raises(ToolError, match=r"\[422\]"):
            mcp_server.search_similar_incidents("   ")
        with pytest.raises(ToolError, match=r"\[422\]"):
            mcp_server.search_similar_incidents("pagos", limit=0)
    finally:
        mcp_server.set_service(None)


def test_mcp_search_sin_indice_semantico_responde_503(mcp_service):
    with pytest.raises(ToolError, match=r"\[503\]"):
        mcp_server.search_similar_incidents("pagos con tarjeta")


def test_factory_sin_postgres_o_sin_clave_usa_heuristica():
    for url, env in [("sqlite:///:memory:", {"GEMINI_API_KEY": "x"}),
                     ("postgresql://u:p@127.0.0.1:1/db", {})]:
        service = create_incident_service(url, env=env)
        assert isinstance(service._duplicate_detector, HeuristicDuplicateDetector)
        assert service._semantic_store is None


def test_factory_con_postgres_y_clave_arma_el_agente_sin_conectarse():
    service = create_incident_service(
        "postgresql://u:p@127.0.0.1:1/db", env={"GEMINI_API_KEY": "clave-de-prueba"}
    )

    assert isinstance(service._duplicate_detector, LangGraphDuplicateDetector)
    assert isinstance(service._duplicate_detector, DuplicateDetectorPort)
    assert isinstance(service._semantic_store, PgVectorIncidentSemanticStore)
    assert isinstance(service._semantic_store, IncidentSemanticSearchPort)


@pytest.mark.skipif(not os.environ.get("TEST_PGVECTOR_URL"), reason="requiere TEST_PGVECTOR_URL")
def test_pgvector_real_indexa_y_busca_por_similitud_coseno():
    store = PgVectorIncidentSemanticStore(
        os.environ["TEST_PGVECTOR_URL"], embeddings=ConceptEmbeddings(dimensions=768)
    )
    store.index_incident("INC-PGV1", *PAGOS_502, "payments-gateway", "OPEN")
    store.index_incident("INC-PGV2", *REDIS_MEM, "sessions-cache", "OPEN")
    store.index_incident("INC-PGV3", *CHECKOUT, "payments-gateway", "RESOLVED")

    open_only = store.search_similar(CHECKOUT[1], exclude_incident_id="INC-PGV3")
    with_resolved = store.search_similar(CHECKOUT[1], only_open=False, limit=3)

    assert [m.incident_id for m in open_only] == ["INC-PGV1"]
    assert "INC-PGV3" in [m.incident_id for m in with_resolved]
    assert 0.99 <= open_only[0].similarity_score <= 1.0
