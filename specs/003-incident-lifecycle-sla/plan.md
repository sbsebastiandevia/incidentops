# Implementation Plan: Ciclo de vida, duplicados y auditoría de SLA

**Branch**: `003-incident-lifecycle-sla` | **Date**: 2026-11-23 | **Spec**: [spec.md](spec.md)

**Input**: Feature specification from `/specs/003-incident-lifecycle-sla/spec.md`

## Summary

Dos casos de uso nuevos en `IncidentService`: `create_incident` (clasifica con el motor de
triaje, busca duplicados abiertos y guarda) y `evaluate_incident_sla` (carga el incidente y lo
evalúa con `sla_calculator`). Se exponen como `POST /api/v1/incidents`,
`GET /api/v1/incidents/{incident_id}/sla` y los subcomandos `create` y `sla`. El adaptador SQLite
guarda equipo y clave de duplicados, con índice `idx_incidents_dup_key (duplicate_group_key, status)`.

## Technical Context

**Language/Version**: Python 3.12 (compatible >= 3.10), `uv`

**Primary Dependencies**: FastAPI + Pydantic v2, Typer (sin dependencias nuevas)

**Storage**: SQLite (`sqlite3`); fechas en TEXT ISO 8601

**Testing**: `pytest` + `TestClient` + `CliRunner`

**Target Platform**: servicio HTTP local y CLI

**Project Type**: web-service + CLI

**Performance Goals**: búsqueda de duplicados por índice, sin recorrer la tabla

**Constraints**: dominio sin imports externos; SQL parametrizado

**Scale/Scope**: decenas de miles de incidentes

## Constitution Check

| Principio | Cómo se cumple | Estado |
| :--- | :--- | :--- |
| I. Dominio único | La clasificación al registrar reutiliza `classify_incident_report`; el SLA, `evaluate_sla_status`. La normalización de fechas vive en `sla_calculator.py`. | OK (ver nota de analyze) |
| II. Hexagonal | Rutas y subcomandos solo llaman a `IncidentService`; la consulta de duplicados es un método del puerto. | OK |
| III. Paridad | `create`/`sla` en CLI ↔ `POST`/`GET .../sla` en REST, mismos errores (422/404 ↔ código 1). | OK |
| IV. `sqlite3` + SQL explícito | Columnas e índice nuevos con `ALTER TABLE` idempotente; consultas parametrizadas. | OK |
| V. BDD + verificación | 5 escenarios → `tests/test_spec_003_lifecycle_sla.py`. | OK |

## Project Structure

### Documentation (this feature)

```text
specs/003-incident-lifecycle-sla/
├── spec.md
├── plan.md
├── tasks.md
└── checklists/requirements.md
```

### Source Code (repository root)

```text
src/
├── domain/
│   ├── models.py            # Incident + recommended_team, duplicate_group_key (Optional, None)
│   └── sla_calculator.py    # + normalize_timestamp(): naive/aware → hora del negocio (UTC-5) sin tzinfo
├── application/
│   └── services.py          # + create_incident, evaluate_incident_sla, IncidentNotFoundError, IncidentRegistration
├── adapters/
│   ├── inbound/api/schemas.py  # + CreateIncidentRequest, IncidentCreatedResponse, SLAEvaluationResponse
│   ├── inbound/api/app.py      # + POST /api/v1/incidents (201), GET /api/v1/incidents/{incident_id}/sla
│   ├── inbound/cli.py          # + create, sla
│   └── outbound/sqlite_repository.py  # + columnas, idx_incidents_dup_key, find_open_duplicates real
tests/
└── test_spec_003_lifecycle_sla.py
```

**Structure Decision**: sin carpetas nuevas; el hito extiende las capas existentes.

## Design Notes

- **Identificador**: `INC-` + `uuid4().hex[:8].upper()` cuando no se envía.
- **Estados válidos al registrar**: `OPEN`, `IN_PROGRESS`, `ESCALATION_REQUIRED`, `RESOLVED`;
  otro valor → `ValidationError` (422 / código 1). Si llega `RESOLVED` sin fecha de resolución,
  se usa la fecha de creación.
- **Duplicados**: `SELECT ... WHERE duplicate_group_key = ? AND status IN ('OPEN','IN_PROGRESS',
  'ESCALATION_REQUIRED') AND incident_id <> ? ORDER BY created_at`. Se consulta antes de guardar.
- **Identificador repetido**: `INSERT OR REPLACE` (upsert), según la quinta aclaración.
- **Fechas**: `normalize_timestamp` convierte fechas con zona a la hora del negocio
  (UTC-5, Colombia, sin horario de verano) y les quita `tzinfo`; las fechas sin zona se
  dejan igual. `evaluate_sla_status` normaliza sus dos entradas, así ninguna combinación
  naive/aware lanza `TypeError`.
- **Errores**: `IncidentNotFoundError` → 404 / código 1; `ValidationError` (incluye referencia
  anterior a la creación) → 422 / código 1.
- **Migración**: si `incidents` ya existe sin las columnas nuevas, se agregan con
  `ALTER TABLE ... ADD COLUMN` tras revisar `PRAGMA table_info`.
- **Resumen H002**: se mantiene igual (solo `OPEN`/`IN_PROGRESS`).

## Complexity Tracking

Sin violaciones de la Constitución.
