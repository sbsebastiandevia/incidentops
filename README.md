# IncidentOps

Servicio de gestión de incidentes del curso *Ingeniería de Software Asistida por IA* (ISIA,
Universidad Nacional de Colombia). Clasifica reportes, detecta duplicados abiertos, calcula SLA
en horario hábil y expone todo por API REST y por CLI, con Arquitectura Hexagonal y persistencia
en SQLite (desarrollo) o PostgreSQL (contenedores).

El repositorio parte del proyecto semilla de la Semana 1 y se construyó con Spec-Driven
Development: cada hito tiene su especificación en `specs/`, las decisiones de arquitectura están
en `docs/adr/` y las reglas no negociables en `.specify/memory/constitution.md`. La bitácora del
proceso está en `SDD_LOG.md`.

## Hitos

| Hito | Qué entrega | Especificación |
| :--- | :--- | :--- |
| H001 | Triaje por `POST /api/v1/incidents/triage` y `cli triage` | `specs/001-triage-endpoint-manual.md` |
| H002 | Resumen de activos por `GET /api/v1/incidents/summary` y `cli summary` | `specs/002-active-incidents-summary/` |
| H003 | Registro, duplicados y SLA: `POST /api/v1/incidents`, `GET /api/v1/incidents/{id}/sla`, `cli create`, `cli sla` | `specs/003-incident-lifecycle-sla/` |
| H004 | PostgreSQL, `GET /health`, `cli health` y Docker Compose | `specs/004-postgres-container-runtime/` |

## Ejecutar en local (sin Docker)

Requiere [`uv`](https://docs.astral.sh/uv/).

```bash
uv sync
uv run ruff check src/
uv run pytest -v
uv run uvicorn src.adapters.inbound.api.app:app --reload   # http://127.0.0.1:8000/docs
uv run python -m src.adapters.inbound.cli --help
```

## Ejecutar con contenedores

```bash
docker compose up --build
curl http://localhost:8000/health      # {"status":"ok","database":"connected"}
```

Las credenciales de `docker-compose.yml` son de desarrollo y se sobreescriben con
`POSTGRES_USER`, `POSTGRES_PASSWORD` y `POSTGRES_DB`.

## Estructura

```
src/domain/            reglas de triaje y SLA (Python puro)
src/application/       IncidentService y puertos
src/adapters/inbound/  FastAPI y Typer
src/adapters/outbound/ SQLite, PostgreSQL y factory por DATABASE_URL
tests/                 pruebas BDD por especificación
```

Herramientas de la Semana 1 que se conservan: `uv run python -m src.context_audit --help`.
