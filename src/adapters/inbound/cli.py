"""Adaptador CLI (Typer): mismos casos de uso que la API y MCP, salida en JSON.

El servicio se arma con src.adapters.outbound.factory.create_incident_service(), que lee
DATABASE_URL (por defecto `sqlite:///:memory:`, que se vacía al terminar cada comando).
"""

import json
from typing import Any, Dict, Optional

import typer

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

app = typer.Typer(help="IncidentOps desde la terminal.", no_args_is_help=True)


@app.callback()
def main() -> None:
    """Comandos de IncidentOps."""


def _service() -> IncidentService:
    return create_incident_service()


def _print_json(payload: Dict[str, Any]) -> None:
    typer.echo(json.dumps(payload, ensure_ascii=False, indent=2))


def _fail(message: str) -> None:
    typer.echo(f"Error: {message}", err=True)
    raise typer.Exit(code=1)


def _parse_datetime(value: Optional[str], option: str):
    try:
        return parse_iso_datetime(value, option)
    except ValueError as exc:
        _fail(str(exc))


@app.command()
def triage(
    incident_id: str = typer.Option(..., "--incident-id", help="Identificador del incidente."),
    raw_text: str = typer.Option(..., "--raw-text", help="Texto libre del reporte."),
) -> None:
    """Clasifica un reporte sin guardarlo."""
    try:
        result = _service().triage_incident(incident_id, raw_text)
    except ValidationError as exc:
        _fail(str(exc))
    _print_json(triage_to_dict(result))


@app.command()
def health() -> None:
    """Chequeo de conectividad con la base configurada en DATABASE_URL."""
    ok = _service().check_health()
    _print_json(health_to_dict(ok))
    if not ok:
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
    _print_json(summary_to_dict(result))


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
    _print_json(registration_to_dict(reg))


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
    _print_json(sla_to_dict(evaluation))


if __name__ == "__main__":
    app()
