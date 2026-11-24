# AGENTS.md — IncidentOps

Guía operativa para agentes de código que trabajen en este repositorio. Describe cómo está
organizado el proyecto hoy y cómo ejecutarlo. Las reglas de arquitectura y de dominio viven en
`.specify/memory/constitution.md` (versión manual previa en `docs/constitution.md`); las
decisiones históricas, en `docs/adr/`.

## Stack

- Python >= 3.10 (fijado en 3.12 con `.python-version`), gestionado con `uv`.
- FastAPI + Pydantic v2 (REST), Typer (CLI), `pytest` + `httpx` (pruebas), Ruff (fronteras).
- Persistencia: SQLite de la librería estándar (`sqlite3`), elegida con `DATABASE_URL`
  (por defecto `sqlite:///:memory:`).

## Estructura (Arquitectura Hexagonal, ADR-003)

```
src/
  domain/              Núcleo puro: models.py, triage_rules.py, sla_calculator.py
  application/         ports.py (IncidentRepositoryPort), services.py (IncidentService)
  adapters/inbound/    api/ (schemas.py, app.py con create_app) y cli.py (Typer)
  adapters/outbound/   sqlite_repository.py, factory.py (create_repository)
  context_audit.py     Auditoría de tokens (Semana 1, no modificar)
tests/                 Pruebas BDD por especificación (test_spec_XXX_*.py)
specs/                 Especificaciones por hito (Spec Kit desde el 002)
.specify/              Spec Kit: constitución, plantillas y scripts (PowerShell)
.opencode/             Comandos /speckit.* y skills (hexagonal-architecture, bdd-acceptance)
```

## Comandos

Siempre desde la raíz del repositorio:

```bash
uv sync
uv run ruff check src/                             # fronteras hexagonales, debe dar "All checks passed!"
uv run pytest -v                                   # pruebas de aceptación
uv run python -m src.domain.triage_rules           # 10 incidentes, debe dar 10/10
uv run python -m src.domain.sla_calculator         # 9 casos borde, debe dar 9/9
uv run python -m src.adapters.outbound.sqlite_repository --records 10000   # benchmark
uv run python -m src.adapters.inbound.cli triage --incident-id INC-1001 --raw-text "HTTP 502 Bad Gateway en pasarela de pagos"
uv run python -m src.adapters.inbound.cli summary --component reporting-api --reference-time 2026-11-09T10:00:00
uv run python -m src.adapters.inbound.cli create --title "Dashboard lento" --raw-text "El dashboard de reportes tarda 5 segundos en cargar" --created-at 2026-11-06T17:00:00
uv run python -m src.adapters.inbound.cli sla --incident-id INC-XXXXXXXX --reference-time 2026-11-09T09:00:00
uv run uvicorn src.adapters.inbound.api.app:app --reload   # API en http://127.0.0.1:8000/docs
```

La CLI usa `DATABASE_URL`; con el valor por defecto (memoria) cada comando arranca vacío. Para
conservar datos entre comandos (`create` y luego `sla`): `DATABASE_URL=sqlite:///./local.db`
(archivo ignorado por git). Las fechas sin zona horaria se interpretan como hora de Colombia
(UTC-5); las que traen zona se convierten en `src/domain/sla_calculator.py`.

## Reglas de trabajo

- Trabajar primero en modo **Plan** (leer, preguntar, proponer) y pasar a **Build** solo con el
  plan aprobado.
- REST y CLI llaman siempre a `IncidentService`; ningún adaptador reimplementa reglas ni abre la
  base de datos directamente (ver skill `hexagonal-architecture`).
- No agregar dependencias sin una especificación que las justifique.
- No cambiar severidades, reglas de SLA ni claves de duplicados sin actualizar los casos
  esperados (`EXPECTED` en `triage_rules.py`, `_run_demo` en `sla_calculator.py`).
- Toda decisión estructural nueva se registra como ADR en `docs/adr/` antes de implementarla.
