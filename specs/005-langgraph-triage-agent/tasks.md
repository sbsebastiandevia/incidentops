---

description: "Tareas del hito 005 - triaje agéntico con respaldo determinista"
---

# Tasks: Triaje agéntico con respaldo determinista

**Input**: `specs/005-langgraph-triage-agent/` (spec.md, plan.md)

**Tests**: incluidos (Constitución, principios V y VI: 100 % offline).

## Phase 1: Foundational

- [x] T001 Extender `TriageResult` con `strategy="heuristic"` y `similar_incident_ids=()` en `src/domain/models.py`
- [x] T002 Agregar `known_triage_categories()` en `src/domain/triage_rules.py`
- [x] T003 Definir `TriageClassifierPort` en `src/application/ports.py`
- [x] T004 Inyectar `triage_classifier` en `IncidentService` y usarlo en `triage_incident` y `create_incident` (`src/application/services.py`)

## Phase 2: User Stories 1–3 — Agente y respaldo (P1)

- [x] T005 [US1] `RuleBasedTriageClassifier` y `LangGraphTriageAgent` (nodos `retrieve_similar_incidents`, `reason_triage`, `fallback_rule_based`) en `src/adapters/outbound/langgraph_triage_agent.py`
- [x] T006 [US1] `create_incident_service()` inyecta el agente con `GEMINI_API_KEY` y las reglas sin ella (`src/adapters/outbound/factory.py`)
- [x] T007 [P] [US1] Escenario 1 (parafraseado) en `tests/test_spec_005_triage_agent.py`
- [x] T008 [P] [US2] Escenario 2 (similares del historial, máximo 3, abiertos y resueltos)
- [x] T009 [P] [US3] Escenario 3 (respaldo por error, falta de clave y literal inválido)

## Phase 3: User Stories 4–5 — Validación y paridad (P2)

- [x] T010 [US5] `strategy`/`triage_strategy` y `similar_incident_ids` en `api/schemas.py`, `api/app.py`, `serializers.py` y `mcp_server.py` (docstrings ampliados)
- [x] T011 [US4] Escenario 4 (entradas vacías sin llamadas al agente)
- [x] T012 [US5] Escenario 5 (paridad REST, CLI, MCP `triage_incident` y `create_incident`)

## Phase 4: Polish

- [x] T013 Actualizar `AGENTS.md`
- [x] T014 Verificar `uv run ruff check src/` y `uv run pytest -v`
- [x] T015 Medir SC-002 en vivo (Casos 2 y 4 por MCP con Gemini real; hecho con el cliente MCP del SDK por stdio, no desde OpenCode) y registrarlo en `TRIAGE_AGENT_LOG.md` (agregada tras `/speckit.analyze`: SC-002 no tenía tarea)

## Dependencies

T001 → T002 → T003 → T004 → T005 → T006 → (T007, T008, T009) → T010 → T011 → T012 → T013–T014.
