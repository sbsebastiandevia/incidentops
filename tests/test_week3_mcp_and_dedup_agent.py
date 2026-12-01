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
