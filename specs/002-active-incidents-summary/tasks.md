---

description: "Tareas del hito 002 - resumen de incidentes activos"
---

# Tasks: Resumen de incidentes activos

**Input**: `specs/002-active-incidents-summary/` (spec.md, plan.md)

**Tests**: incluidos; la Constitución (principio V) exige una prueba por escenario.

## Phase 1: Foundational

- [x] T001 Definir `IncidentRepositoryPort` en `src/application/ports.py`
- [x] T002 Crear `SQLiteIncidentRepository` en `src/adapters/outbound/sqlite_repository.py` (esquema, índice `(component, status)`, `INNER JOIN sla_policies`, benchmark) y eliminar `src/incident_repository.py`
- [x] T003 Crear `create_repository(database_url)` en `src/adapters/outbound/factory.py`
- [x] T004 Inyectar el repositorio en `IncidentService` sin romper `triage_incident` (H001)

## Phase 2: User Story 1 + 2 + 3 — Resumen por API (P1/P2)

- [x] T005 [US1] Implementar `get_active_incidents_summary(component_filter, reference_time)` en `src/application/services.py`
- [x] T006 [P] [US1] Agregar `ActiveIncidentItem` y `ActiveIncidentsSummaryResponse` en `src/adapters/inbound/api/schemas.py`
- [x] T007 [US1] Agregar `GET /api/v1/incidents/summary` en `src/adapters/inbound/api/app.py` y armar el servicio con la factory
- [x] T008 [P] [US1] Pruebas `test_bdd_resumen_global_excluye_resueltos`, `test_bdd_resumen_filtrado_por_componente`, `test_bdd_resumen_vacio_devuelve_ceros` en `tests/test_spec_002_summary.py`

## Phase 3: User Story 4 — Resumen por CLI (P3)

- [x] T009 [US4] Agregar `summary [--component] [--reference-time]` en `src/adapters/inbound/cli.py` usando `DATABASE_URL`
- [x] T010 [US4] Prueba `test_bdd_cli_summary_devuelve_los_mismos_totales` y caso de fecha inválida

## Phase 4: Polish

- [x] T011 Prueba de cumplimiento de `IncidentRepositoryPort` por `SQLiteIncidentRepository`
- [x] T012 Actualizar `AGENTS.md` (estructura, `DATABASE_URL`, comandos `summary` y benchmark)
- [x] T013 Verificar `uv run ruff check src/` y `uv run pytest -v`
- [x] T014 Ejecutar el benchmark con 10 000 filas y comparar con SC-003 (agregada tras `/speckit.analyze`: SC-003 no tenía tarea)

## Dependencies

T001 → T002 → T003 → T004 → T005 → (T006, T007) → T008 → T009 → T010 → T011–T014.
