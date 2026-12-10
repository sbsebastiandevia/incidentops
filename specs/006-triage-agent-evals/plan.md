# Implementation Plan: Evaluación cuantitativa del agente de triaje

**Branch**: `006-triage-agent-evals` | **Date**: 2026-12-09 | **Spec**: `specs/006-triage-agent-evals/spec.md`

## Summary

Reutilizar la infraestructura de la Práctica Guiada de la Semana 4 (`evals/seed_corpus.py`,
`evals/common.py`, `evals/inspect_eval.py`, perfil `eval`) para una segunda suite: golden de
triaje, tres scorers deterministas, un juez LLM y un runner con dos corridas. No se toca `src/`.

## Technical Context

**Language/Version**: Python 3.12 (`uv`)
**Primary Dependencies**: `mlflow>=3.14.0` (instalado 3.18.1), LangGraph + `langchain-google-genai` ya existentes
**Storage**: `db-eval` (PostgreSQL 16 + pgvector, `:5433/incidentops_eval`) y MLflow (SQLite) en `:5000`
**Testing**: `pytest` 100 % offline con `tests/fakes.py` (`FakeStructuredLLM`, `InMemorySemanticStore`)
**Constraints**: cuota gratuita de Gemini (máximo 2 filas en paralelo con `MLFLOW_GENAI_EVAL_MAX_WORKERS`)

## Constitution Check

| Principio | Cómo se cumple |
| :--- | :--- |
| I. Dominio determinista | Los scorers leen `SeverityLevel` y `TeamName` de `src/domain/models.py`; no copian literales. |
| II. Hexagonal | `evals/` importa adaptadores outbound; nada de `src/` importa `evals/` ni `mlflow`. |
| V. BDD | Cinco escenarios con un `test_bdd_*` cada uno en `tests/test_week4_triage_evals.py`. |
| VI. IA detrás de puertos | El agente se evalúa por `classify()` (el puerto), sin entrar a sus nodos. |
| VII. Evaluación fuera del núcleo | `evals/`, perfil `eval`, guarda `_eval`, juez por `GEMINI_JUDGE_MODEL`, pruebas offline y calibración humana en `EVALS_LOG.md`. |

Resultado: sin violaciones.

## Project Structure

```
evals/
  common.py                  # load_golden, configure_mlflow, traced, format_summary (ya existe)
  seed_corpus.py             # prepare_eval_environment (ya existe)
  inspect_eval.py            # reporte Markdown por corrida (ya existe)
  datasets/triage_golden.json        # NUEVO
  scorers/triage_scorers.py          # NUEVO
  run_triage_eval.py                 # NUEVO
tests/test_week4_triage_evals.py     # NUEVO
EVALS_LOG.md                         # NUEVO (bitácora)
```

## Design Decisions

1. `build_classifiers(environment, triage_model)` recibe el modelo ya construido. El runner pasa
   Gemini real y la prueba pasa `FakeStructuredLLM`, así se prueba el armado de las corridas sin red.
2. `predict_fn` se envuelve con `mlflow.trace(name="predict_fn")` y se apaga el auto-tracing.
   Motivo: LangGraph ejecuta los nodos en hilos y el auto-tracing de Gemini deja la llamada al LLM
   como raíz de la traza; sin el span `predict_fn` el inspector no ve las entradas ni la salida.
3. El juez recibe `inputs` y `outputs`, no `expectations` (ver Clarifications).
4. Paralelismo de 2 filas para no agotar la cuota por minuto.

## Complexity Tracking

Ninguna desviación de la Constitución.
