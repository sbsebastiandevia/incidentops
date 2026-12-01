# Implementation Plan: Triaje agéntico con respaldo determinista

**Branch**: `005-langgraph-triage-agent` | **Date**: 2026-12-01 | **Spec**: [spec.md](spec.md)

**Input**: Feature specification from `/specs/005-langgraph-triage-agent/spec.md`

## Summary

Se introduce `TriageClassifierPort` y se inyecta en `IncidentService`, que lo usa tanto en
`triage_incident` como en `create_incident`. `LangGraphTriageAgent` (outbound) es un
`StateGraph` con tres nodos: `retrieve_similar_incidents` (consulta
`IncidentSemanticSearchPort`), `reason_triage` (Gemini con salida estructurada) y
`fallback_rule_based` (reglas del dominio vía `RuleBasedTriageClassifier`). `TriageResult` gana
`strategy` y `similar_incident_ids`, y REST, CLI y MCP los exponen.

## Technical Context

**Language/Version**: Python 3.12 (compatible >= 3.10), `uv`

**Primary Dependencies**: LangGraph 1.2, langchain-google-genai 4.5, mcp 2.3 (ya instaladas en la Semana 3; sin dependencias nuevas)

**Storage**: sin cambios de esquema; usa el índice `incident_embeddings` de pgvector

**Testing**: `pytest` con dobles de `tests/fakes.py` (índice en memoria y LLM falso)

**Target Platform**: servicio HTTP, CLI y servidor MCP por stdio

**Project Type**: web-service + CLI + servidor MCP

**Performance Goals**: un triaje con agente = 1 búsqueda de embeddings + 1 llamada al LLM; timeout de 20 s y 1 reintento antes del respaldo

**Constraints**: dominio sin imports de IA; pruebas 100 % offline; contratos previos intactos

**Scale/Scope**: un reporte por llamada

## Constitution Check

| Principio | Cómo se cumple | Estado |
| :--- | :--- | :--- |
| I. Dominio único y puro | `TriageResult` solo gana dos campos con valores por defecto; `classify_incident_report` queda intacto como línea base. Se agrega en el dominio un catálogo de solo lectura (`known_triage_categories()`) derivado de `TRIAGE_RULES` para el prompt. | OK |
| II. Hexagonal | Puerto en `application/ports.py`; agente y adaptador de reglas en `adapters/outbound/langgraph_triage_agent.py`; inbound lo recibe ya armado desde `create_incident_service()`; Ruff bloquea `langgraph`/`langchain_*` fuera de outbound. | OK |
| III. Paridad | `strategy` y `similar_incident_ids` en `TriageResponse`, CLI `triage` y MCP `triage_incident`; `triage_strategy` y `similar_incident_ids` en el registro por REST, CLI y MCP. | OK |
| IV. Persistencia | Sin cambios de esquema ni de SQL. | OK |
| V. BDD + verificación | 5 escenarios → `tests/test_spec_005_triage_agent.py`. | OK |
| VI. IA tras puertos | Respaldo automático ante falta de clave, excepción, timeout y literales inválidos; pruebas con LLM falso. | OK |

## Project Structure

### Documentation (this feature)

```text
specs/005-langgraph-triage-agent/
├── spec.md
├── plan.md
├── tasks.md
└── checklists/requirements.md
```

### Source Code (repository root)

```text
src/
├── domain/
│   ├── models.py            # TriageResult + strategy="heuristic", similar_incident_ids=()
│   └── triage_rules.py      # + known_triage_categories() (catálogo para el prompt)
├── application/
│   ├── ports.py             # + TriageClassifierPort.classify(incident_id, raw_text)
│   └── services.py          # + triage_classifier inyectable; triage y create lo usan
├── adapters/
│   ├── inbound/
│   │   ├── api/schemas.py   # TriageResponse + strategy, similar_incident_ids;
│   │   │                    # IncidentCreatedResponse + triage_strategy, similar_incident_ids
│   │   ├── api/app.py
│   │   ├── serializers.py   # registro con triage_strategy y similar_incident_ids
│   │   └── mcp_server.py    # docstrings de triage_incident y create_incident ampliados
│   └── outbound/
│       ├── langgraph_triage_agent.py  # NUEVO: RuleBasedTriageClassifier, LangGraphTriageAgent
│       └── factory.py       # create_incident_service() inyecta agente o reglas
tests/test_spec_005_triage_agent.py    # NUEVO
```

**Structure Decision**: el cambio sigue el diagrama de ADR-005; no se crean carpetas nuevas.

## Design Notes

- **Grafo**: `START → retrieve_similar_incidents → reason_triage → (válido) END | (error) fallback_rule_based → END`.
- **Recuperación**: `search_similar(raw_text, limit=3, only_open=False, exclude_incident_id=incident_id, min_similarity=0.45)`. Una excepción deja la lista vacía y el grafo sigue.
- **Prompt**: criterios de severidad P0–P3 por impacto (no por urgencia), equipos válidos, catálogo de componentes y claves conocidas (de las reglas) e incidentes similares (ID, título, componente, estado, similitud y fragmento).
- **Salida estructurada** (Pydantic interno al adaptador): `severity`, `component`, `recommended_team`, `symptom`, `rationale`. La clave se arma como `<component>:<symptom>`.
- **Validación**: `severity` ∈ `SeverityLevel`, `recommended_team` ∈ `TeamName` y `component`/`symptom` en `kebab-case`. Si algo falla, se va al respaldo (se valida contra el dominio, no contra el `Literal` de Pydantic, para que un valor inválido no lance una excepción opaca).
- **Respaldo**: `RuleBasedTriageClassifier(strategy="heuristic_fallback")` conserva los `similar_incident_ids` que sí se recuperaron. `classify()` envuelve todo el grafo en `try/except`, así que nunca propaga un error del proveedor.
- **Factory**: con `GEMINI_API_KEY`, `LangGraphTriageAgent` (con índice semántico si `DATABASE_URL` es PostgreSQL; sin él, `similar_incident_ids` queda vacío); sin clave, `RuleBasedTriageClassifier()`.
- **Compatibilidad**: `IncidentService(repository)` sin clasificador sigue usando `classify_incident_report` (`strategy="heuristic"`), y así las pruebas 001–004 no cambian.
- **Riesgo aceptado (analyze F1)**: al registrar, el detector heurístico de respaldo compara la clave que produjo el clasificador. El prompt pide reutilizar las claves del catálogo para que los dos motores coincidan; si el modelo inventa una clave nueva, ese respaldo encuentra menos duplicados.

## Complexity Tracking

Sin violaciones de la Constitución.
