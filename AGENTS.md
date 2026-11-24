# AGENTS.md — IncidentOps

Guía operativa para agentes de código que trabajen en este repositorio. Describe cómo está
organizado el proyecto hoy y cómo ejecutarlo. Las reglas de arquitectura y de dominio viven en
`docs/constitution.md`; las decisiones históricas, en `docs/adr/`.

## Stack

- Python >= 3.10 (fijado en 3.12 con `.python-version`), gestionado con `uv`.
- FastAPI + Pydantic v2 (REST), Typer (CLI), `pytest` + `httpx` (pruebas).
- Persistencia: SQLite de la librería estándar (`sqlite3`).

## Estructura (Arquitectura Hexagonal, ADR-003)

```
src/
  domain/              Núcleo puro: models.py, triage_rules.py, sla_calculator.py
  application/         services.py (IncidentService, ValidationError)
  adapters/inbound/    api/ (schemas.py, app.py con create_app) y cli.py (Typer)
  incident_repository.py  Repositorio SQLite heredado (N+1 intencional, se extrae en H002)
  context_audit.py     Auditoría de tokens (Semana 1, no modificar)
tests/                 Pruebas BDD por especificación (test_spec_XXX_*.py)
specs/                 Especificaciones por hito
data/sample_incidents.json
```

## Comandos

Siempre desde la raíz del repositorio:

```bash
uv sync
uv run pytest -v                                   # pruebas de aceptación
uv run python -m src.domain.triage_rules           # 10 incidentes, debe dar 10/10
uv run python -m src.domain.sla_calculator         # 9 casos borde, debe dar 9/9
uv run python -m src.adapters.inbound.cli triage --incident-id INC-1001 --raw-text "HTTP 502 Bad Gateway en pasarela de pagos"
uv run uvicorn src.adapters.inbound.api.app:app --reload   # API en http://127.0.0.1:8000/docs
```

## Reglas de trabajo

- Trabajar primero en modo **Plan** (leer, preguntar, proponer) y pasar a **Build** solo con el
  plan aprobado.
- REST y CLI llaman siempre a `IncidentService`; ningún adaptador reimplementa reglas.
- No agregar dependencias sin una especificación que las justifique.
- No cambiar severidades, reglas de SLA ni claves de duplicados sin actualizar los casos
  esperados (`EXPECTED` en `triage_rules.py`, `_run_demo` en `sla_calculator.py`).
- Toda decisión estructural nueva se registra como ADR en `docs/adr/` antes de implementarla.
