# Implementation Plan: Persistencia relacional dedicada y runtime en contenedores

**Branch**: `004-postgres-container-runtime` | **Date**: 2026-11-23 | **Spec**: [spec.md](spec.md)

**Input**: Feature specification from `/specs/004-postgres-container-runtime/spec.md`

## Summary

Nuevo adaptador secundario `PostgresIncidentRepository` (psycopg 3, sin ORM) que cumple
`IncidentRepositoryPort`; la factory lo elige por `DATABASE_URL`. Se agrega el caso de uso
`IncidentService.check_health()`, expuesto como `GET /health` (200/503) y subcomando `health`.
Se empaqueta con `Dockerfile` (python:3.12-slim + uv), `.dockerignore` y `docker-compose.yml`
con `db` (postgres:16-alpine) y `api`.

## Technical Context

**Language/Version**: Python 3.12 (compatible >= 3.10), `uv`

**Primary Dependencies**: FastAPI, Typer, `psycopg[binary]` 3.3 (nueva, aprobada en ADR-004)

**Storage**: SQLite (desarrollo/pruebas) y PostgreSQL 16 (producción); fechas TEXT ISO 8601

**Testing**: `pytest`; PostgreSQL real solo si existe `TEST_POSTGRES_URL` (si no, se omite)

**Target Platform**: Linux en contenedor; desarrollo en Windows/macOS/Linux

**Project Type**: web-service + CLI

**Performance Goals**: `/health` < 1 s con contenedores arriba (SC-002)

**Constraints**: sin ORM; SQL parametrizado `%s`; dominio y aplicación sin cambios de imports

**Scale/Scope**: un nodo de base de datos

## Constitution Check

| Principio | Cómo se cumple | Estado |
| :--- | :--- | :--- |
| I. Dominio único | No se toca `src/domain/`. | OK |
| II. Hexagonal | `psycopg` solo se importa en `src/adapters/outbound/postgres_repository.py`; la factory lo importa de forma diferida; inbound sigue usando la factory (`TID251` lo vigila). | OK |
| III. Paridad | `GET /health` ↔ `health`, mismo `check_health()`. | OK |
| IV. Persistencia dual (v1.1.0) | SQL parametrizado `%s`, `INSERT ... ON CONFLICT DO UPDATE`, mismos índices, fechas TEXT, `SELECT 1` real. | OK |
| V. BDD + verificación | 4 escenarios → `tests/test_spec_004_runtime_health.py`; ruff + pytest sin Docker. | OK |

## Project Structure

### Documentation (this feature)

```text
specs/004-postgres-container-runtime/
├── spec.md
├── plan.md
├── tasks.md
└── checklists/requirements.md
```

### Source Code (repository root)

```text
src/
├── application/services.py               # + check_health()
├── adapters/
│   ├── inbound/api/schemas.py            # + HealthResponse
│   ├── inbound/api/app.py                # + GET /health (200/503)
│   ├── inbound/cli.py                    # + health
│   └── outbound/
│       ├── postgres_repository.py        # NUEVO: PostgresIncidentRepository
│       └── factory.py                    # + postgresql:// y postgres://
tests/test_spec_004_runtime_health.py     # NUEVO
Dockerfile                                # NUEVO
.dockerignore                             # NUEVO
docker-compose.yml                        # NUEVO
.gitattributes                            # NUEVO: LF en Dockerfile/compose/sh
```

**Structure Decision**: el cambio queda en la capa de adaptadores, como previó ADR-003.

## Design Notes

- **Conexión**: una conexión corta por operación (`psycopg.connect(url, row_factory=dict_row,
  connect_timeout=3)` como context manager). Evita conexiones muertas si `db` se reinicia y deja
  `/health` volver a 200 sin reiniciar la API.
- **Esquema perezoso**: el constructor no se conecta; el esquema (`CREATE TABLE IF NOT EXISTS`,
  `idx_incidents_component_status`, `idx_incidents_dup_key`, políticas de SLA con
  `ON CONFLICT (severity) DO UPDATE`) se crea en la primera operación de datos. Así crear el
  servicio nunca falla y el chequeo puede responder 503 en lugar de tumbar el proceso.
- **Upsert**: `INSERT ... ON CONFLICT (incident_id) DO UPDATE SET ...` (equivale al
  `INSERT OR REPLACE` de SQLite).
- **`check_health()`**: `SELECT 1` en una conexión nueva; cualquier `psycopg.Error` → `False`.
- **Factory**: `postgresql://` y `postgres://` → `PostgresIncidentRepository(url)` con import
  diferido; un esquema desconocido sigue lanzando `ValueError`.
- **Docker**: imagen `python:3.12-slim`, `uv` copiado desde `ghcr.io/astral-sh/uv`,
  `uv sync --frozen --no-dev`, usuario sin privilegios, `CMD uvicorn ... --host 0.0.0.0`.
  Healthcheck de `api` con `python -c urllib...` (la imagen slim no trae `curl`).
- **Compose**: `db` con `POSTGRES_*` desde variables con valores por defecto de desarrollo,
  volumen `pgdata`, healthcheck `pg_isready`; `api` con `DATABASE_URL` hacia `db`,
  `depends_on: db: condition: service_healthy`, puerto 8000.

## Complexity Tracking

Sin violaciones de la Constitución.
