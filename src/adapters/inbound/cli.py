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
from src.application.services import IncidentService, ValidationError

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
def summary(
    component: Optional[str] = typer.Option(None, "--component", help="Filtra por componente."),
    reference_time: Optional[str] = typer.Option(
        None, "--reference-time", help="Instante ISO 8601 de evaluación (por defecto, ahora)."
    ),
) -> None:
    """Resumen de incidentes activos (OPEN e IN_PROGRESS)."""
    reference = _parse_datetime(reference_time, "--reference-time")
    _print_json(asdict(_service().get_active_incidents_summary(component, reference)))


if __name__ == "__main__":
    app()
