# Implementation Plan: Resumen de incidentes activos

**Branch**: `002-active-incidents-summary` | **Date**: 2026-11-23 | **Spec**: [spec.md](spec.md)

**Input**: Feature specification from `/specs/002-active-incidents-summary/spec.md`

## Summary

Exponer `GET /api/v1/incidents/summary` y el subcomando CLI `summary` sobre un único caso de uso,
`IncidentService.get_active_incidents_summary(component_filter, reference_time)`. Para eso se
introduce el puerto `IncidentRepositoryPort` y se extrae del repositorio heredado de la Semana 1
un adaptador SQLite sin el N+1: una sola consulta con `INNER JOIN sla_policies` y filtro en SQL
apoyado por el índice compuesto `(component, status)`.

## Technical Context

**Language/Version**: Python 3.12 (compatible >= 3.10), gestionado con `uv`

**Primary Dependencies**: FastAPI + Pydantic v2, Typer (sin dependencias nuevas)

**Storage**: SQLite (`sqlite3` estándar). URL por `DATABASE_URL`, por defecto `sqlite:///:memory:`

**Testing**: `pytest` con `TestClient` y `CliRunner`; SQLite en memoria o en `tmp_path`

**Target Platform**: servicio HTTP local y CLI multiplataforma

**Project Type**: web-service + CLI (un solo proyecto)

**Performance Goals**: resumen filtrado sobre 10 000 filas en menos de 17 ms (SC-003, mitad de la línea base)

**Constraints**: sin ORMs, SQL parametrizado, dominio sin imports externos

**Scale/Scope**: decenas de miles de incidentes, sin paginación

## Constitution Check

| Principio | Cómo se cumple | Estado |
| :--- | :--- | :--- |
| I. Dominio único | El SLA de cada ítem lo calcula `evaluate_sla_status`; el repositorio solo entrega entidades. | OK |
| II. Hexagonal | Puerto en `src/application/ports.py`; la API y la CLI obtienen el repositorio con `factory.create_repository`. | OK |
| III. Paridad | Ruta y subcomando llaman al mismo método del servicio. | OK |
| IV. `sqlite3` + SQL explícito | Consulta parametrizada con `INNER JOIN` e índice; se elimina el `SELECT *` + N+1. | OK |
| V. BDD + verificación | 4 escenarios → `tests/test_spec_002_summary.py`; `ruff check src/` en verde. | OK |

## Project Structure

### Documentation (this feature)

```text
specs/002-active-incidents-summary/
├── spec.md
├── plan.md
├── tasks.md
└── checklists/requirements.md
```

No se generan `research.md`, `data-model.md`, `quickstart.md` ni `contracts/`: el contrato cabe en
este plan y separarlo solo duplicaría texto.

### Source Code (repository root)

```text
src/
├── application/
│   ├── ports.py                 # NUEVO: IncidentRepositoryPort (Protocol, runtime_checkable)
│   └── services.py              # + repositorio inyectado, get_active_incidents_summary, DTOs del resumen
├── adapters/
│   ├── inbound/
│   │   ├── api/schemas.py       # + ActiveIncidentItem, ActiveIncidentsSummaryResponse
│   │   ├── api/app.py           # + GET /api/v1/incidents/summary; servicio armado con la factory
│   │   └── cli.py               # + summary [--component] [--reference-time]
│   └── outbound/
│       ├── sqlite_repository.py # NUEVO: SQLiteIncidentRepository (extraído y optimizado)
│       └── factory.py           # NUEVO: create_repository(database_url)
└── incident_repository.py       # SE ELIMINA (reemplazado por sqlite_repository.py)
tests/
├── conftest.py                  # + fixtures de repositorio en memoria y DATABASE_URL temporal
└── test_spec_002_summary.py     # NUEVO
```

**Structure Decision**: se mantiene la estructura hexagonal de ADR-003. La configuración de Ruff
(`select = ["E4","E7","E9","F","TID"]`, `ruff.toml` jerárquicos con `TID251`/`TID252`) ya quedó
en el repositorio con la incorporación de Spec Kit y se reutiliza sin cambios.

## Design Notes

- **Puerto**: `save_incident`, `get_incident`, `find_open_duplicates`, `list_active_incidents`,
  `check_health`. En este hito se usan `save_incident` (preparar datos en las pruebas),
  `list_active_incidents` y `check_health`; `find_open_duplicates` queda declarado para H003.
- **Consulta**: `SELECT i.* FROM incidents i INNER JOIN sla_policies p ON p.severity = i.severity
  WHERE i.status IN ('OPEN','IN_PROGRESS') [AND i.component = ?] ORDER BY i.created_at`.
- **Índice**: `CREATE INDEX IF NOT EXISTS idx_incidents_component_status ON incidents(component, status)`.
- **Hilos**: la conexión se abre con `check_same_thread=False` porque FastAPI atiende rutas
  síncronas en un pool de hilos.
- **Factory**: `None`, `""` o `sqlite:///:memory:` → memoria; `sqlite:///<ruta>` → archivo; otro
  esquema → `ValueError` (otros motores requieren ADR).
- **Benchmark**: `python -m src.adapters.outbound.sqlite_repository --records 10000` conserva la
  medición de la Semana 1 para comparar con SC-003.

## Complexity Tracking

Sin violaciones de la Constitución.
