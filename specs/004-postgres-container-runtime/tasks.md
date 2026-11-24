---

description: "Tareas del hito 004 - PostgreSQL y runtime en contenedores"
---

# Tasks: Persistencia relacional dedicada y runtime en contenedores

**Input**: `specs/004-postgres-container-runtime/` (spec.md, plan.md)

**Tests**: incluidos (Constitución, principio V).

## Phase 1: Setup

- [ ] T001 `uv add "psycopg[binary]"` (ADR-004)

## Phase 2: User Story 2 — Selección por DATABASE_URL (P1)

- [ ] T002 [US2] `PostgresIncidentRepository` en `src/adapters/outbound/postgres_repository.py` (dict_row, `%s`, `ON CONFLICT DO UPDATE`, índices, esquema perezoso, `check_health`)
- [ ] T003 [US2] `postgresql://` y `postgres://` en `src/adapters/outbound/factory.py`
- [ ] T004 [US2] Pruebas de selección y cumplimiento de `IncidentRepositoryPort` para ambos motores, y de esquema no soportado

## Phase 3: User Story 1 — Chequeo de salud (P1)

- [ ] T005 [US1] `IncidentService.check_health()` en `src/application/services.py`
- [ ] T006 [P] [US1] `HealthResponse` y `GET /health` (200/503) en `src/adapters/inbound/api/`
- [ ] T007 [P] [US1] Subcomando `health` en `src/adapters/inbound/cli.py`
- [ ] T008 [US1] Pruebas `/health` 200, `/health` 503 con doble de prueba y CLI `health`

## Phase 4: User Story 3 — Contenedores (P2)

- [ ] T009 [US3] `Dockerfile`, `.dockerignore` y `docker-compose.yml` (`db` + `api`)
- [ ] T010 [US3] Prueba de estructura de los archivos Docker, incluido usuario sin privilegios (`USER`) y exclusiones de `.dockerignore` (NFR-004/006, agregado tras `/speckit.analyze`)
- [ ] T011 [US3] Prueba de integración contra PostgreSQL real, activada solo con `TEST_POSTGRES_URL`

## Phase 5: Polish

- [ ] T012 Actualizar `AGENTS.md` y `README.md` (Docker, `DATABASE_URL`, `health`)
- [ ] T013 Verificar `uv run ruff check src/`, `uv run pytest -v` (< 10 s, NFR-005), CLI `health` y `docker compose config -q`
- [ ] T014 Con Docker disponible: `docker compose up --build`, `/health` = ok, `docker compose stop db` → 503, `start db` → ok (edge case de recuperación, agregado tras `/speckit.analyze`)

## Dependencies

T001 → T002 → T003 → T004 → T005 → (T006, T007) → T008 → T009 → T010 → T011 → T012–T013.
