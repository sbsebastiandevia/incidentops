"""Adaptador CLI (Typer): mismos casos de uso que la API, salida en JSON.

El repositorio se elige con la variable de entorno DATABASE_URL
(por defecto `sqlite:///:memory:`, que se vacía al terminar cada comando).
"""

import json
import os
from dataclasses import asdict
from datetime import datetime
from typing import Any, Dict, Optional

import typer

from src.adapters.outbound.factory import create_repository
from src.application.services import IncidentNotFoundError, IncidentService, ValidationError

app = typer.Typer(help="IncidentOps desde la terminal.", no_args_is_help=True)


@app.callback()
def main() -> None:
    """Comandos de IncidentOps."""


def _service() -> IncidentService:
    return IncidentService(create_repository(os.environ.get("DATABASE_URL")))


def _json_default(value: Any) -> str:
    if isinstance(value, datetime):
        return value.isoformat()
    raise TypeError(f"No serializable: {type(value).__name__}")


def _print_json(payload: Dict[str, Any]) -> None:
    typer.echo(json.dumps(payload, ensure_ascii=False, indent=2, default=_json_default))


def _fail(message: str) -> None:
    typer.echo(f"Error: {message}", err=True)
    raise typer.Exit(code=1)


def _parse_datetime(value: Optional[str], option: str) -> Optional[datetime]:
    if value is None:
        return None
    try:
        return datetime.fromisoformat(value)
    except ValueError:
        _fail(f"{option} debe ser una fecha ISO 8601, por ejemplo 2026-11-09T09:00:00")


@app.command()
def triage(
    incident_id: str = typer.Option(..., "--incident-id", help="Identificador del incidente."),
    raw_text: str = typer.Option(..., "--raw-text", help="Texto libre del reporte."),
) -> None:
    """Clasifica un reporte sin guardarlo."""
    try:
        result = IncidentService().triage_incident(incident_id, raw_text)
    except ValidationError as exc:
        _fail(str(exc))
    _print_json(asdict(result))


@app.command()
def health() -> None:
    """Chequeo de conectividad con la base configurada en DATABASE_URL."""
    if _service().check_health():
        _print_json({"status": "ok", "database": "connected"})
        return
    _print_json({"status": "error", "database": "unavailable"})
    raise typer.Exit(code=1)


@app.command()
def summary(
    component: Optional[str] = typer.Option(None, "--component", help="Filtra por componente."),
    reference_time: Optional[str] = typer.Option(
        None, "--reference-time", help="Instante ISO 8601 de evaluación (por defecto, ahora)."
    ),
) -> None:
    """Resumen de incidentes activos (OPEN e IN_PROGRESS)."""
    reference = _parse_datetime(reference_time, "--reference-time")
    try:
        result = _service().get_active_incidents_summary(component, reference)
    except ValidationError as exc:
        _fail(str(exc))
    _print_json(asdict(result))


@app.command()
def create(
    title: str = typer.Option(..., "--title", help="Descripción corta del incidente."),
    raw_text: str = typer.Option(..., "--raw-text", help="Texto libre del reporte."),
    incident_id: Optional[str] = typer.Option(
        None, "--incident-id", help="Identificador (por defecto INC-<HEX8>)."
    ),
    created_at: Optional[str] = typer.Option(
        None, "--created-at", help="Fecha ISO 8601 de creación (por defecto, ahora)."
    ),
    status: Optional[str] = typer.Option(None, "--status", help="Estado inicial (por defecto OPEN)."),
) -> None:
    """Registra un incidente y avisa si ya hay otro equivalente abierto."""
    created = _parse_datetime(created_at, "--created-at")
    try:
        reg = _service().create_incident(title, raw_text, incident_id, created, status)
    except ValidationError as exc:
        _fail(str(exc))
    _print_json({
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
    })


@app.command()
def sla(
    incident_id: str = typer.Option(..., "--incident-id", help="Incidente a auditar."),
    reference_time: Optional[str] = typer.Option(
        None, "--reference-time", help="Instante ISO 8601 de evaluación (por defecto, ahora)."
    ),
) -> None:
    """Audita el SLA de un incidente registrado."""
    reference = _parse_datetime(reference_time, "--reference-time")
    try:
        evaluation = _service().evaluate_incident_sla(incident_id, reference)
    except (IncidentNotFoundError, ValidationError) as exc:
        _fail(str(exc))
    _print_json(asdict(evaluation))


if __name__ == "__main__":
    app()
