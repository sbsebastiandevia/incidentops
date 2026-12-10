---

description: "Tareas del hito 006 - evaluación cuantitativa del agente de triaje"
---

# Tasks: Evaluación cuantitativa del agente de triaje

**Input**: `specs/006-triage-agent-evals/` (spec.md, plan.md)

**Tests**: incluidos (Constitución, principios V y VII: 100 % offline).

## Phase 1: Foundational (ya hecho en la Práctica Guiada de la Semana 4)

- [x] T001 Perfil `eval` (`db-eval` :5433 y `mlflow` :5000) y volúmenes en `docker-compose.yml`
- [x] T002 `mlflow` en `pyproject.toml`/`uv.lock`; variables nuevas en `.env.example`
- [x] T003 `mlflow` prohibido en `src/domain/ruff.toml`, `src/application/ruff.toml` y `src/adapters/inbound/ruff.toml`
- [x] T004 `evals/seed_corpus.py` con la guarda `_eval` y `evals/common.py`

## Phase 2: User Story 1 — Golden dataset (P1)

- [x] T005 [US1] `evals/datasets/triage_golden.json` con TRIAGE-01..10
- [x] T006 [P] [US1] Escenario 1 en `tests/test_week4_triage_evals.py`

## Phase 3: User Stories 2–3 — Scorers deterministas (P1)

- [x] T007 [US2] `severity_exact_match` y `team_exact_match` en `evals/scorers/triage_scorers.py`
- [x] T008 [US3] `domain_contract_and_strategy` con literales de `src/domain/models.py`
- [x] T009 [P] [US2] Escenario 2
- [x] T010 [P] [US3] Escenario 3

## Phase 4: User Story 4 — Juez LLM (P2)

- [x] T011 [US4] `build_triage_rationale_judge` (solo `{{ inputs }}` y `{{ outputs }}`)
- [x] T012 [P] [US4] Escenario 4

## Phase 5: User Story 5 — Runner (P1)

- [x] T013 [US5] `evals/run_triage_eval.py` con `build_classifiers(environment, triage_model)`, `--skip-judge` y resumen
- [x] T014 [P] [US5] Escenario 5 y pruebas de frontera (Ruff bloquea `mlflow`, ningún `src/` lo importa)

## Phase 6: Polish

- [x] T015 Actualizar `AGENTS.md` con los comandos de evaluación
- [x] T016 Verificar `uv run ruff check src/ evals/ tests/` y `uv run pytest -v`
- [x] T017 Corrida en vivo contra `db-eval` + MLflow y métricas en `EVALS_LOG.md` (agregada tras `/speckit.analyze`: SC-002 no tenía tarea)
- [ ] T018 Calibración Humano-vs-Juez de los 10 casos en `EVALS_LOG.md` (agregada tras `/speckit.analyze`: SC-003 no tenía tarea)

## Dependencies

T001–T004 → T005 → (T006, T007, T008) → (T009, T010) → T011 → T012 → T013 → T014 → T015–T016 → T017 → T018.
