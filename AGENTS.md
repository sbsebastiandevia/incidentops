# AGENTS.md — IncidentOps

Guía operativa para agentes de código que trabajen en este repositorio. Describe cómo está
organizado el proyecto hoy y cómo ejecutarlo. Las reglas de arquitectura y de dominio viven en
`.specify/memory/constitution.md` (versión manual previa en `docs/constitution.md`); las
decisiones históricas, en `docs/adr/`.

## Stack

- Python >= 3.10 (fijado en 3.12 con `.python-version`), gestionado con `uv`.
- FastAPI + Pydantic v2 (REST), Typer (CLI), `pytest` + `httpx` (pruebas), Ruff (fronteras).
- Persistencia dual (ADR-004), elegida con `DATABASE_URL`:
  - `sqlite:///...` o variable ausente (por defecto `sqlite:///:memory:`) → `sqlite3` estándar.
  - `postgresql://...` → PostgreSQL con `psycopg[binary]`, sin ORM.
- Runtime: Docker Compose con `api` (python:3.12-slim + uv) y `db` (`pgvector/pgvector:pg16`).
- Semana 3: servidor MCP (`mcp` v2, `MCPServer`, stdio), índice semántico en pgvector con
  embeddings `gemini-embedding-001` (768 dims) y agente LangGraph de duplicados con Gemini.
  Sin PostgreSQL o sin `GEMINI_API_KEY` todo funciona con la heurística determinista.
- Semana 4 (ADR-006): evaluación con MLflow 3 en `evals/` (fuera de `src/`). Scorers
  deterministas (`@scorer`) + juez LLM (`make_judge` con `gemini:/<GEMINI_JUDGE_MODEL>`), corpus
  aislado en `db-eval` (`EVAL_DATABASE_URL`, base terminada en `_eval`). `mlflow` está prohibido
  por Ruff en `src/domain/`, `src/application/` y `src/adapters/inbound/`.
- H005 (ADR-005): el triaje pasa por `TriageClassifierPort`. Con `GEMINI_API_KEY` clasifica
  `LangGraphTriageAgent` (`strategy="langgraph_agent"`, con `similar_incident_ids` si hay
  pgvector); sin clave o ante fallos, las reglas (`strategy="heuristic_fallback"`).

## Estructura (Arquitectura Hexagonal, ADR-003)

```
src/
  domain/              Núcleo puro: models.py, triage_rules.py, sla_calculator.py
  application/         ports.py (IncidentRepositoryPort), services.py (IncidentService)
  adapters/inbound/    api/ (schemas.py, app.py), cli.py (Typer), mcp_server.py (MCP) y
                       serializers.py (JSON compartido por CLI y MCP)
  adapters/outbound/   sqlite_repository.py, postgres_repository.py, pgvector_semantic_store.py,
                       langgraph_duplicate_detector.py, langgraph_triage_agent.py (H005:
                       LangGraphTriageAgent + RuleBasedTriageClassifier) y factory.py
                       (create_repository, create_incident_service: único punto de composición)
  context_audit.py     Auditoría de tokens (Semana 1, no modificar)
evals/                 Evaluación con MLflow (ADR-006): seed_corpus.py, common.py, inspect_eval.py,
                       run_dedup_eval.py, run_triage_eval.py, scorers/ y datasets/ (golden JSON)
tests/                 Pruebas BDD por especificación (test_spec_XXX_*.py, test_week4_*.py)
specs/                 Especificaciones por hito (Spec Kit desde el 002)
.specify/              Spec Kit: constitución, plantillas y scripts (PowerShell)
.opencode/             Comandos /speckit.* y skills (hexagonal-architecture, bdd-acceptance, adr-writer)
Dockerfile, .dockerignore, docker-compose.yml
```

## Comandos

Siempre desde la raíz del repositorio:

```bash
uv sync
uv run ruff check src/                             # fronteras hexagonales, debe dar "All checks passed!"
uv run pytest -v                                   # pruebas de aceptación (no requieren Docker)
uv run python -m src.domain.triage_rules           # 10 incidentes, debe dar 10/10
uv run python -m src.domain.sla_calculator         # 9 casos borde, debe dar 9/9
uv run python -m src.adapters.outbound.sqlite_repository --records 10000   # benchmark
uv run python -m src.adapters.inbound.cli health
uv run python -m src.adapters.inbound.cli triage --incident-id INC-1001 --raw-text "HTTP 502 Bad Gateway en pasarela de pagos"
uv run python -m src.adapters.inbound.cli summary --component reporting-api --reference-time 2026-11-09T10:00:00
uv run python -m src.adapters.inbound.cli create --title "Dashboard lento" --raw-text "El dashboard de reportes tarda 5 segundos en cargar" --created-at 2026-11-06T17:00:00
uv run python -m src.adapters.inbound.cli sla --incident-id INC-XXXXXXXX --reference-time 2026-11-09T09:00:00
uv run uvicorn src.adapters.inbound.api.app:app --reload   # API en http://127.0.0.1:8000/docs

uv run python -m src.adapters.inbound.mcp_server   # servidor MCP por stdio (lo lanza OpenCode, ver opencode.json)

# Seguridad (Semana 5, ADR-007): evals adversariales sin juez, antes/después
uv run --env-file .env python -m evals.run_dedup_security_eval --run-name dedup_hardened_after
uv run --env-file .env python -m evals.run_triage_security_eval --run-name triage_hardened_after
uv run ruff check --select S src/
uv run pytest --cov=src/domain --cov=src/application --cov-fail-under=80

# Evaluaciones (Semana 4, ADR-006): necesitan db-eval (:5433), MLflow (:5000) y GEMINI_API_KEY
docker compose --profile eval up -d db-eval mlflow  # solo los contenedores de evaluación
uv run --env-file .env python -m evals.seed_corpus             # siembra los 8 incidentes en db-eval
uv run --env-file .env python -m evals.run_dedup_eval          # dedup: baseline vs. agente (+ juez)
uv run --env-file .env python -m evals.run_triage_eval         # triaje: reglas vs. agente (+ juez)
uv run --env-file .env python -m evals.run_triage_eval --skip-judge   # solo scorers deterministas
uv run --env-file .env python -m evals.inspect_eval --experiment incidentops-triage-evals --output evals/triage_report.md
uv run ruff check src/ evals/ tests/               # incluye el bloqueo de mlflow en el núcleo

docker compose config -q && echo "Compose OK"      # valida la definición sin daemon
docker compose up -d db                            # solo PostgreSQL + pgvector en localhost:5432
docker compose up --build                          # api + db; luego http://localhost:8000/health
```

La CLI usa `DATABASE_URL`; con el valor por defecto (memoria) cada comando arranca vacío. Para
conservar datos entre comandos (`create` y luego `sla`): `DATABASE_URL=sqlite:///./local.db`
(archivo ignorado por git). Las fechas sin zona horaria se interpretan como hora de Colombia
(UTC-5); las que traen zona se convierten en `src/domain/sla_calculator.py`.

La prueba contra PostgreSQL real se activa con `TEST_POSTGRES_URL`, por ejemplo:
`docker run -d --name pg-test -e POSTGRES_PASSWORD=test -p 55432:5432 postgres:16-alpine` y
`TEST_POSTGRES_URL=postgresql://postgres:test@localhost:55432/postgres uv run pytest -v`.

Variables de entorno: copiar `.env.example` a `.env` (ignorado por git). `opencode.json` las
recibe con `{env:...}`, así que deben estar cargadas en la terminal que abre OpenCode. La prueba
de pgvector real se activa con `TEST_PGVECTOR_URL`.

## Reglas de trabajo

- El servidor MCP usa stdio: nunca escribir en stdout desde `src/` (logs y avisos a `sys.stderr`).
  Los errores previstos en herramientas MCP se lanzan como `ToolError` para que el mensaje llegue
  al cliente; cualquier otra excepción la oculta el SDK.
- Toda prueba de IA es offline: dobles de `tests/fakes.py` (índice en memoria y LLM falso).

- Trabajar primero en modo **Plan** (leer, preguntar, proponer) y pasar a **Build** solo con el
  plan aprobado.
- REST y CLI llaman siempre a `IncidentService`; ningún adaptador reimplementa reglas ni abre la
  base de datos directamente (ver skill `hexagonal-architecture`).
- No agregar dependencias sin una especificación que las justifique.
- No cambiar severidades, reglas de SLA ni claves de duplicados sin actualizar los casos
  esperados (`EXPECTED` en `triage_rules.py`, `_run_demo` en `sla_calculator.py`).
- Toda decisión estructural nueva se registra como ADR en `docs/adr/` (skill `adr-writer`) y se
  lleva a la Constitución con `/speckit.constitution` antes de especificar el hito.
