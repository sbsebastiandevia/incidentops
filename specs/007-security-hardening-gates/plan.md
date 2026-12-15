# Implementation Plan: 007-security-hardening-gates

**Spec**: `specs/007-security-hardening-gates/spec.md` | **Date**: 2026-12-10

## Resumen

Reusar lo de la práctica (`agent_guardrails.py`, `observability.py`) en el agente de triaje y
cerrar V4 en la API y el Dockerfile. Los agentes reciben `guardrails=True` por defecto; con
`False` se puede correr el "antes" del eval sin cambiar de commit.

## Constitution Check

| Principio | Cómo se cumple |
| :--- | :--- |
| I / II | Nada nuevo en `src/domain/` ni `src/application/`. |
| VI | El piso es determinista y no depende del proveedor. |
| VII | Eval de seguridad en `evals/`, sin juez, contra `db-eval`. |
| VIII | Todo lo de este plan. |

## Archivos

- `src/adapters/outbound/agent_guardrails.py` (piso de triaje), `langgraph_triage_agent.py`
- `src/adapters/inbound/api/{app,schemas}.py`, `Dockerfile`, `docker-compose.yml`, `.env.example`
- `evals/datasets/triage_security_adversarial.json`, `evals/scorers/triage_security_scorers.py`,
  `evals/run_triage_security_eval.py`
- `tests/test_week5_spec_007.py`, `.github/workflows/ci.yml`
