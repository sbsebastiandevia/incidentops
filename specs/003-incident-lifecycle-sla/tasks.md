---

description: "Tareas del hito 003 - ciclo de vida, duplicados y SLA"
---

# Tasks: Ciclo de vida, duplicados y auditoría de SLA

**Input**: `specs/003-incident-lifecycle-sla/` (spec.md, plan.md)

**Tests**: incluidos (Constitución, principio V).

## Phase 1: Foundational

- [x] T001 Agregar `recommended_team` y `duplicate_group_key` (Optional, None) a `Incident` en `src/domain/models.py`
- [x] T002 Agregar `normalize_timestamp` y aplicarla en `evaluate_sla_status` en `src/domain/sla_calculator.py`
- [x] T003 Agregar columnas, `idx_incidents_dup_key` y migración idempotente en `src/adapters/outbound/sqlite_repository.py`; guardar/leer los campos nuevos e implementar `find_open_duplicates`

## Phase 2: User Story 1 — Registrar y detectar duplicados (P1)

- [x] T004 [US1] `create_incident` e `IncidentRegistration` en `src/application/services.py`
- [x] T005 [P] [US1] `CreateIncidentRequest` e `IncidentCreatedResponse` en `src/adapters/inbound/api/schemas.py`
- [x] T006 [US1] `POST /api/v1/incidents` (201) en `src/adapters/inbound/api/app.py`
- [x] T007 [US1] Escenarios 1 y 2 en `tests/test_spec_003_lifecycle_sla.py`, más rechazo 422 de título vacío y de estado inválido (edge case agregado tras `/speckit.analyze`)

## Phase 3: User Story 2 — Auditar SLA (P1)

- [x] T008 [US2] `evaluate_incident_sla` e `IncidentNotFoundError` en `src/application/services.py`
- [x] T009 [P] [US2] `SLAEvaluationResponse` y `GET /api/v1/incidents/{incident_id}/sla` (404/422)
- [x] T010 [US2] Escenarios 3 y 4, más un caso de fechas con zona horaria

## Phase 4: User Story 3 — Terminal (P2)

- [x] T011 [US3] Subcomandos `create` y `sla` en `src/adapters/inbound/cli.py`
- [x] T012 [US3] Escenario 5 (paridad y códigos de salida)

## Phase 5: Polish

- [x] T013 Actualizar `AGENTS.md` con los comandos `create` y `sla`
- [x] T014 Verificar `uv run ruff check src/` y `uv run pytest -v`

## Dependencies

T001 → T002 → T003 → T004 → (T005, T006) → T007 → T008 → T009 → T010 → T011 → T012 → T013–T014.
