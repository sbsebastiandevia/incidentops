"""Serialización JSON compartida por los adaptadores primarios de texto (CLI y MCP).

Mantener un solo lugar evita que la terminal y el cliente MCP vean campos distintos
para el mismo caso de uso.
"""

from dataclasses import asdict
from datetime import datetime
from typing import Any, Dict, Optional

from src.application.services import ActiveIncidentsSummary, IncidentRegistration
from src.domain.models import SimilarIncidentMatch, SLAEvaluation, TriageResult


def to_jsonable(value: Any) -> Any:
    """Convierte fechas a ISO 8601 y tuplas a listas, recursivamente."""
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, dict):
        return {k: to_jsonable(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [to_jsonable(v) for v in value]
    return value


def triage_to_dict(result: TriageResult) -> Dict[str, Any]:
    return to_jsonable(asdict(result))


def registration_to_dict(reg: IncidentRegistration) -> Dict[str, Any]:
    return to_jsonable({
        "incident_id": reg.incident.incident_id,
        "title": reg.incident.title,
        "status": reg.incident.status,
        "created_at": reg.incident.created_at,
        "severity": reg.triage.severity,
        "component": reg.triage.component,
        "recommended_team": reg.triage.recommended_team,
        "duplicate_group_key": reg.triage.duplicate_group_key,
        "rationale": reg.triage.rationale,
        "is_duplicate": reg.is_duplicate,
        "duplicate_of": reg.duplicate_of,
        "duplicate_strategy": reg.duplicate_strategy,
        "triage_strategy": reg.triage.strategy,
        "similar_incident_ids": reg.triage.similar_incident_ids,
    })


def similar_to_dict(match: SimilarIncidentMatch) -> Dict[str, Any]:
    return to_jsonable(asdict(match))


def summary_to_dict(summary: ActiveIncidentsSummary) -> Dict[str, Any]:
    return to_jsonable(asdict(summary))


def sla_to_dict(evaluation: SLAEvaluation) -> Dict[str, Any]:
    return to_jsonable(asdict(evaluation))


def health_to_dict(ok: bool) -> Dict[str, str]:
    if ok:
        return {"status": "ok", "database": "connected"}
    return {"status": "error", "database": "unavailable"}


def parse_iso_datetime(value: Optional[str], field_name: str) -> Optional[datetime]:
    """Parsea ISO 8601; lanza ValueError con un mensaje claro si el formato no es válido."""
    if value is None or not str(value).strip():
        return None
    try:
        return datetime.fromisoformat(str(value).strip())
    except ValueError as exc:
        raise ValueError(
            f"'{field_name}' debe ser una fecha ISO 8601, por ejemplo 2026-11-09T09:00:00"
        ) from exc
