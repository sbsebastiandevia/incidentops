# Feature Specification: Evaluación cuantitativa del agente de triaje

**Feature Branch**: `006-triage-agent-evals`

**Created**: 2026-12-09

**Status**: Clarified

**Input**: User description: "Queremos evaluar cuantitativamente el desempeño del Agente de Triaje (`LangGraphTriageAgent`) frente al motor determinista por reglas (`RuleBasedTriageClassifier`) sobre los incidentes representativos del sistema, midiendo exactitud de severidad, exactitud de equipo, cumplimiento del contrato/estrategia y calidad de la justificación técnica con un juez LLM en nuestro servidor local de MLflow."

**Decisión de arquitectura**: `docs/adr/006-plataforma-evaluacion-agentes-mlflow.md` (Constitución v2.1.0, principio VII).

## Clarifications

### Session 2026-12-09

- Q: ¿Qué valor de `strategy` se espera de cada clasificador? → A: El agente marca `"langgraph_agent"` (nombre real del código desde H005). El baseline se arma como `RuleBasedTriageClassifier(strategy="heuristic_baseline")`; la guía lo escribe `strategy_name=...`, pero en este repositorio el parámetro se llama `strategy`. Si el agente cae a reglas, la salida trae `"heuristic_fallback"`. Todos los casos del golden esperan `"langgraph_agent"`, así que el baseline saca 0 en `domain_contract_and_strategy` a propósito: esa métrica mide si respondió el agente.
- Q: ¿Qué recibe `predict_fn` y qué devuelve? → A: Recibe exactamente las llaves de `inputs` del golden (`incident_id`, `raw_text`), porque `mlflow.genai.evaluate` llama `predict_fn(**inputs)`. Devuelve `severity`, `component`, `recommended_team`, `duplicate_group_key`, `rationale`, `strategy` y `similar_incident_ids` (lista).
- Q: ¿Qué IDs llevan los casos y cómo se evita que el agente se encuentre a sí mismo en pgvector? → A: TRIAGE-01 a 07 usan el ID original (INC-1001, INC-1002, INC-1003, INC-1004, INC-1005, INC-1007, INC-1010), que también está sembrado en `db-eval`. El agente excluye su propio `incident_id` al buscar similares, así que no se ve a sí mismo. TRIAGE-08, 09 y 10 usan INC-T302, INC-T305 e INC-4201, que no están en el corpus.
- Q: ¿Qué ve el juez? → A: Solo `{{ inputs }}` y `{{ outputs }}`. No ve `{{ expectations }}`: la exactitud ya la miden los scorers deterministas, y el juez califica si la justificación se apoya en el reporte y explica la severidad y el equipo elegidos. Así un error de severidad y una mala justificación se cuentan por separado.
- Q: ¿Qué modelo usa el juez? → A: `GEMINI_JUDGE_MODEL`, con `gemini-2.5-flash` por defecto en el código, como pide la guía. En esta cuenta Google ya no ofrece `gemini-2.5-flash` a usuarios nuevos, así que `.env` usa `gemini-3.5-flash`: es distinto del modelo del agente (`gemini-3.5-flash-lite`) y más capaz. Siempre con `generate_rationale_first=True`.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Un golden dataset confiable de triaje (Priority: P1)

El equipo necesita un conjunto fijo de casos con la respuesta correcta para poder comparar
clasificadores con los mismos datos cada vez.

**Why this priority**: sin casos de referencia no hay nada que medir.

**Independent Test**: leer `evals/datasets/triage_golden.json` y validar estructura y cobertura.

**Acceptance Scenarios**:

1. **Given** el archivo `evals/datasets/triage_golden.json`, **When** se carga, **Then** tiene 10 casos `TRIAGE-01` a `TRIAGE-10`, cada uno con `inputs` (`incident_id`, `raw_text`) y `expectations` (`severity`, `recommended_team`, `expected_agent_strategy`, `notes`), cubre las cuatro severidades `P0`–`P3` y los cuatro equipos válidos, y no repite `incident_id`.

---

### User Story 2 - Medir exactitud de severidad y equipo (Priority: P1)

Operaciones quiere saber en cuántos casos cada clasificador acierta la severidad y el equipo.

**Why this priority**: una severidad equivocada cambia el SLA y a quién se despierta.

**Independent Test**: llamar a los scorers con salidas correctas e incorrectas.

**Acceptance Scenarios**:

1. **Given** un caso que espera `P0` y `Backend-Core`, **When** se califica una salida con `P0`/`Backend-Core` y otra con `P3` o `Data-DBA`, **Then** `severity_exact_match` y `team_exact_match` devuelven `"yes"` para la primera y `"no"` para la segunda, con un `rationale` que dice qué se esperaba.

---

### User Story 3 - Detectar respuestas fuera del contrato o degradadas (Priority: P1)

Si el agente devuelve un literal inválido o se cae a las reglas sin que nadie se entere, la
exactitud por sí sola puede esconderlo.

**Why this priority**: una degradación silenciosa a reglas se ve como "funciona" hasta que llega un reporte parafraseado.

**Independent Test**: calificar salidas válidas, con literales fuera del dominio y con `heuristic_fallback`.

**Acceptance Scenarios**:

1. **Given** un caso que espera `strategy="langgraph_agent"`, **When** `domain_contract_and_strategy` califica una salida válida del agente, una con `heuristic_fallback`, una del baseline (`heuristic_baseline`), una con severidad `P5` y una con equipo `Ops`, **Then** solo la primera recibe `"yes"` y cada `"no"` explica el motivo.

---

### User Story 4 - Juez LLM configurable y construible sin red (Priority: P2)

El juez de justificaciones tiene que poder cambiar de modelo por entorno y construirse en las
pruebas sin llamar a Gemini.

**Why this priority**: el modelo del juez afecta el sesgo; cambiarlo no debe requerir tocar código.

**Independent Test**: construir el juez con y sin `GEMINI_JUDGE_MODEL`.

**Acceptance Scenarios**:

1. **Given** que `GEMINI_JUDGE_MODEL` no está definida, **When** se construye `build_triage_rationale_judge()`, **Then** el juez se llama `triage_rationale_quality` y usa `gemini:/gemini-2.5-flash`; **and given** `GEMINI_JUDGE_MODEL=gemini-3.5-flash`, **then** usa `gemini:/gemini-3.5-flash`, sin ninguna llamada de red.

---

### User Story 5 - Comparar baseline y agente en MLflow (Priority: P1)

El equipo quiere ver lado a lado, en el mismo experimento, cómo le va a las reglas y al agente.

**Why this priority**: es la evidencia que justifica (o no) mantener el agente.

**Independent Test**: armar las dos corridas con dobles y verificar nombres, estrategia y uso del corpus.

**Acceptance Scenarios**:

1. **Given** el corpus semilla de `db-eval` (los 8 incidentes canónicos), **When** el runner arma las corridas del experimento `incidentops-triage-evals`, **Then** existen exactamente `triage_rules_baseline` (`RuleBasedTriageClassifier`, `strategy="heuristic_baseline"`) y `triage_langgraph_agent` (`LangGraphTriageAgent` con el índice semántico de `db-eval`); para TRIAGE-09 el agente devuelve `strategy="langgraph_agent"` con INC-1001 entre `similar_incident_ids`, y ningún archivo de `src/` cambia ni importa `mlflow`.

### Edge Cases

- Gemini responde 503 o 429 durante la corrida: el agente cae a `heuristic_fallback` y `domain_contract_and_strategy` lo marca `"no"`; la corrida termina igual.
- El juez falla (modelo no disponible, cuota): MLflow guarda el error en el Feedback y la métrica del juez queda sin valor; las métricas deterministas siguen siendo válidas. `--skip-judge` permite correr solo las deterministas.
- `EVAL_DATABASE_URL` vacía, no PostgreSQL, sin `_eval` o igual a `DATABASE_URL`: el runner se detiene antes de conectarse.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: `evals/datasets/triage_golden.json` MUST contener los 10 casos TRIAGE-01..10 descritos en el taller, con la estructura del escenario 1.
- **FR-002**: `evals/scorers/triage_scorers.py` MUST exponer `severity_exact_match`, `team_exact_match` y `domain_contract_and_strategy` como `@scorer` que devuelven `Feedback` `"yes"`/`"no"` con `rationale`.
- **FR-003**: `domain_contract_and_strategy` MUST validar los literales contra `SeverityLevel` y `TeamName` del dominio (sin copiarlos) y comparar `strategy` con `expected_agent_strategy`.
- **FR-004**: `build_triage_rationale_judge(judge_model=None)` MUST usar `make_judge` con `name="triage_rationale_quality"`, `model=f"gemini:/{modelo}"`, `feedback_value_type=Literal["yes", "no"]` y `generate_rationale_first=True`, con instrucciones que solo usen variables reservadas de MLflow.
- **FR-005**: `evals/run_triage_eval.py` MUST preparar `db-eval` con `prepare_eval_environment()`, usar el experimento `incidentops-triage-evals` en `MLFLOW_TRACKING_URI`, ejecutar las corridas `triage_rules_baseline` y `triage_langgraph_agent`, soportar `--skip-judge` e imprimir un resumen comparativo.
- **FR-006**: Ningún archivo de `src/` MUST cambiar para este hito; `mlflow` sigue prohibido en el núcleo.
- **FR-007**: `tests/test_week4_triage_evals.py` MUST cubrir los 5 escenarios sin red, Docker ni MLflow.

### Key Entities

- **Caso golden**: `case_id`, `category`, `inputs` y `expectations` (respuesta de referencia).
- **Corrida**: una ejecución nombrada de `mlflow.genai.evaluate` con un clasificador y los mismos scorers.
- **Feedback**: veredicto `"yes"`/`"no"` de un scorer o del juez, con su `rationale`.

## Success Criteria *(mandatory)*

- **SC-001**: `uv run ruff check src/ evals/ tests/` termina en `All checks passed!` y `uv run pytest -v` pasa al 100 % (heredadas + Semana 4).
- **SC-002**: Una corrida en vivo registra las 4 métricas `*/mean` de ambas corridas en `incidentops-triage-evals` y quedan copiadas en `EVALS_LOG.md`.
- **SC-003**: Los 10 veredictos del juez sobre `triage_langgraph_agent` se comparan contra un veredicto humano en `EVALS_LOG.md` (matriz 2×2 y acuerdo simple).

## Assumptions

- La evaluación usa la cuota gratuita de Gemini; puede haber 503/429 y se reportan tal cual.
- Si Docker no está disponible, `db-eval` y `mlflow` pueden correr como procesos locales en los mismos puertos (5433 y 5000) sin cambiar el código.
