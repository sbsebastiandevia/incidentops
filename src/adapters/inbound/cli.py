"""Adaptador CLI (Typer): mismos casos de uso que la API, salida en JSON."""

import json
from dataclasses import asdict
from typing import Any, Dict

import typer

from src.application.services import IncidentService, ValidationError

app = typer.Typer(help="IncidentOps desde la terminal.", no_args_is_help=True)


@app.callback()
def main() -> None:
    """Comandos de IncidentOps."""


def _print_json(payload: Dict[str, Any]) -> None:
    typer.echo(json.dumps(payload, ensure_ascii=False, indent=2))


def _fail(message: str) -> None:
    typer.echo(f"Error: {message}", err=True)
    raise typer.Exit(code=1)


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


if __name__ == "__main__":
    app()
