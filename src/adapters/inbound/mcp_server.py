"""Adaptador primario MCP (Model Context Protocol) de IncidentOps.

Tercer adaptador primario junto a FastAPI y Typer: expone los casos de uso de
IncidentService como herramientas MCP sobre transporte stdio para clientes de IA
(por ejemplo OpenCode). No contiene reglas de negocio.

Regla de stdio: stdout transporta las tramas JSON-RPC del protocolo. Nada en este
módulo escribe en stdout; los diagnósticos van a sys.stderr mediante `logging`.

Ejecución: uv run python -m src.adapters.inbound.mcp_server
"""

import logging
import sys
from typing import Any, Dict, Optional

from mcp.server import MCPServer
from mcp.server.mcpserver.exceptions import ToolError

from src.adapters.inbound.serializers import (
    health_to_dict,
    parse_iso_datetime,
    registration_to_dict,
    sla_to_dict,
    summary_to_dict,
    triage_to_dict,
)
from src.adapters.outbound.factory import create_incident_service
from src.application.services import IncidentNotFoundError, IncidentService, ValidationError

logging.basicConfig(
    stream=sys.stderr, level=logging.INFO, format="%(asctime)s [incidentops-mcp] %(message)s"
)
logger = logging.getLogger("incidentops.mcp")

mcp = MCPServer(
    "incidentops",
    instructions=(
        "Herramientas de IncidentOps para clasificar, registrar y auditar incidentes de "
        "software. Las fechas sin zona horaria se interpretan como hora de Colombia (UTC-5)."
    ),
)

_service: Optional[IncidentService] = None


def get_service() -> IncidentService:
    """Devuelve el IncidentService del proceso, creándolo desde el entorno la primera vez."""
    global _service
    if _service is None:
        _service = create_incident_service()
        logger.info("IncidentService inicializado desde DATABASE_URL")
    return _service


def set_service(service: Optional[IncidentService]) -> None:
    """Inyecta un servicio (usado por las pruebas con dobles en memoria)."""
    global _service
    _service = service


def _validation_error(exc: Exception) -> ToolError:
    # ToolError = falla prevista: el cliente recibe is_error=True con este mensaje.
    # Cualquier otra excepción la trata el SDK como caída y oculta el texto al modelo.
    return ToolError(f"[422] Entrada inválida: {exc}")


@mcp.tool()
def triage_incident(incident_id: str, raw_text: str) -> Dict[str, Any]:
    """Clasifica un reporte de incidente SIN guardarlo (solo consulta, no modifica estado).

    Úsala cuando necesites saber la severidad, el componente afectado y el equipo de
    guardia de un reporte en lenguaje natural, por ejemplo para orientar a un usuario o
    decidir si escalar, sin crear un registro. Para registrar el incidente usa
    `create_incident`.

    Args:
        incident_id: Identificador del reporte, por ejemplo "INC-1001". No puede estar
            vacío ni contener solo espacios.
        raw_text: Texto libre del reporte tal como lo escribió el usuario. No puede estar
            vacío ni contener solo espacios.

    Returns:
        Diccionario con:
        - incident_id (str): el identificador recibido.
        - severity (str): "P0" (caída total o fuga de datos), "P1", "P2" o "P3".
        - component (str): componente afectado, por ejemplo "payments-gateway".
        - recommended_team (str): "Backend-Core", "Platform-SRE", "Data-DBA" o "Security-IAM".
        - duplicate_group_key (str): clave "<componente>:<síntoma>" para agrupar reportes
          equivalentes, por ejemplo "payments-gateway:http-502-outage".
        - rationale (str): justificación de la severidad.
        - consistency_ratio (float): 1.0 para clasificaciones deterministas.

    Errors:
        - "[422] Entrada inválida" si incident_id o raw_text están vacíos.
    """
    try:
        return triage_to_dict(get_service().triage_incident(incident_id, raw_text))
    except ValidationError as exc:
        raise _validation_error(exc) from exc


@mcp.tool()
def create_incident(
    title: str,
    raw_text: str,
    incident_id: Optional[str] = None,
    created_at: Optional[str] = None,
) -> Dict[str, Any]:
    """Registra un incidente de forma persistente y avisa si ya hay otro equivalente abierto.

    MODIFICA ESTADO: guarda el incidente en la base de datos configurada. Si el
    identificador ya existe, actualiza ese registro (no crea un duplicado). Clasifica el
    reporte con el mismo motor de `triage_incident` y busca incidentes abiertos
    (OPEN, IN_PROGRESS o ESCALATION_REQUIRED) que describan el mismo problema; los
    incidentes RESOLVED nunca cuentan como duplicados.

    Args:
        title: Descripción corta del incidente. Obligatoria, no vacía.
        raw_text: Texto completo del reporte. Obligatorio, no vacío.
        incident_id: Identificador opcional. Si es None se genera "INC-" seguido de 8
            caracteres hexadecimales en mayúscula.
        created_at: Fecha de creación opcional en ISO 8601, por ejemplo
            "2026-11-06T17:00:00". Si es None se usa el instante actual. Sin zona
            horaria se interpreta como hora de Colombia (UTC-5).

    Returns:
        Diccionario con incident_id, title, status ("OPEN"), created_at (ISO 8601),
        severity, component, recommended_team, duplicate_group_key, rationale,
        is_duplicate (bool) y duplicate_of (lista de IDs de incidentes abiertos
        equivalentes, vacía si no hay).

    Errors:
        - "[422] Entrada inválida" si title o raw_text están vacíos o created_at no es
          ISO 8601.
        - Error de conexión si la base de datos configurada no está disponible.
    """
    try:
        created = parse_iso_datetime(created_at, "created_at")
        reg = get_service().create_incident(title, raw_text, incident_id, created)
    except (ValidationError, ValueError) as exc:
        raise _validation_error(exc) from exc
    return registration_to_dict(reg)


@mcp.tool()
def get_active_incidents_summary(
    component: Optional[str] = None, reference_time: Optional[str] = None
) -> Dict[str, Any]:
    """Resume los incidentes activos (OPEN e IN_PROGRESS) y su estado de SLA. Solo consulta.

    Úsala para responder "¿qué está abierto ahora?", "¿cuántos incumplen SLA?" o para
    revisar un componente concreto. Los incidentes RESOLVED y ESCALATION_REQUIRED no
    aparecen en este resumen.

    Args:
        component: Componente opcional para filtrar, por ejemplo "payments-gateway". Si es
            None se incluyen todos los componentes.
        reference_time: Instante opcional ISO 8601 contra el que se miden los minutos
            transcurridos. Si es None se usa el instante actual.

    Returns:
        Diccionario con reference_time (ISO 8601), total_active (int), breached_count
        (int) e incidents (lista). Cada incidente trae incident_id, title, component,
        severity, status, elapsed_minutes, is_breached y requires_escalation. Sin
        coincidencias devuelve total_active=0, breached_count=0 e incidents=[].

    Errors:
        - "[422] Entrada inválida" si reference_time no es ISO 8601 o es anterior a la
          creación de algún incidente activo.
    """
    try:
        reference = parse_iso_datetime(reference_time, "reference_time")
        summary = get_service().get_active_incidents_summary(component, reference)
    except (ValidationError, ValueError) as exc:
        raise _validation_error(exc) from exc
    return summary_to_dict(summary)


@mcp.tool()
def evaluate_incident_sla(incident_id: str, reference_time: Optional[str] = None) -> Dict[str, Any]:
    """Audita el SLA de un incidente registrado en un instante de referencia. Solo consulta.

    P0 (60 min) y P1 (240 min) cuentan tiempo de calendario 24/7. P2 (480 min) y P3
    (1440 min) cuentan solo horario hábil, lunes a viernes de 08:00 a 18:00. Un incidente
    sin resolver requiere escalamiento al consumir el 75 % de su SLA y sigue
    requiriéndolo después de incumplirlo.

    Args:
        incident_id: Identificador de un incidente ya registrado con `create_incident`.
        reference_time: Instante opcional ISO 8601 de evaluación. Si es None se usa el
            instante actual. Debe ser igual o posterior a la creación del incidente.

    Returns:
        Diccionario con incident_id, severity, elapsed_minutes, allowed_minutes,
        remaining_minutes (negativo si ya incumplió), is_breached y requires_escalation.

    Errors:
        - "[404] No existe el incidente" si el identificador no está registrado.
        - "[422] Entrada inválida" si incident_id está vacío, reference_time no es ISO 8601
          o es anterior a la creación del incidente.
    """
    try:
        reference = parse_iso_datetime(reference_time, "reference_time")
        evaluation = get_service().evaluate_incident_sla(incident_id, reference)
    except IncidentNotFoundError as exc:
        raise ToolError(f"[404] {exc}") from exc
    except (ValidationError, ValueError) as exc:
        raise _validation_error(exc) from exc
    return sla_to_dict(evaluation)


@mcp.tool()
def check_health() -> Dict[str, str]:
    """Comprueba la conectividad real con la base de datos configurada. Solo consulta.

    Ejecuta una consulta `SELECT 1` contra la base indicada por DATABASE_URL. Úsala antes
    de registrar incidentes o cuando otra herramienta falle por conexión.

    Returns:
        {"status": "ok", "database": "connected"} si la base responde, o
        {"status": "error", "database": "unavailable"} si no responde. Nunca lanza error.
    """
    return health_to_dict(get_service().check_health())


def main() -> None:
    logger.info("Servidor MCP incidentops iniciando (transporte stdio)")
    mcp.run()


if __name__ == "__main__":
    main()
