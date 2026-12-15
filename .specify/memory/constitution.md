<!--
Sync Impact Report (/speckit.constitution, 2026-12-09)
- Versión: 2.0.0 -> 2.1.0 (MINOR: se agrega un principio y se amplían restricciones).
- Agregado: VII. Evaluación sistemática de agentes fuera del núcleo (ADR-006).
- Modificado: V (Ruff cubre src/ evals/ tests/), Restricciones técnicas (mlflow bloqueado y
  stack de evaluación).
- Plantillas: plan-template.md y tasks-template.md sin cambios (el chequeo de Constitución ya
  lee todos los principios).
- Pendiente: ninguno.
-->
# Constitución de IncidentOps

## Core Principles

### I. Núcleo de dominio determinista y único

Las reglas de negocio viven solo en `src/domain/` (`models.py`, `triage_rules.py`,
`sla_calculator.py`) y ningún adaptador las reimplementa. El dominio MUST permanecer 100 % puro
y determinista: sin SDKs de LLM, LangGraph, MCP, drivers de BD ni red.

- `classify_incident_report` es la clasificación determinista de referencia (ADR-005): el mismo
  texto MUST producir siempre la misma severidad, componente, equipo y clave de duplicados
  `<componente>:<síntoma>`. Es la línea base y el respaldo garantizado de cualquier otro
  clasificador.
- La severidad depende del impacto, no de palabras de urgencia del reportante ("hoy", "urgente").
- SLA: P0 = 60 min y P1 = 240 min en reloj 24/7; P2 = 480 min y P3 = 1440 min en horario hábil
  L-V 08:00-18:00 (ADR-002).
- Un incidente sin resolver MUST escalar al consumir el 75 % de su SLA y MUST seguir escalando
  después de incumplirlo.
- Equipos válidos: `Backend-Core`, `Platform-SRE`, `Data-DBA`, `Security-IAM`. Estados válidos:
  `OPEN`, `IN_PROGRESS`, `ESCALATION_REQUIRED`, `RESOLVED`.

Razón: si cada interfaz calcula el SLA a su manera, dos pantallas mostrarán estados distintos para
el mismo incidente.

### II. Arquitectura Hexagonal estricta (ADR-003)

- `src/domain/` MUST NOT importar frameworks, HTTP, drivers de BD, ORMs ni otras capas del
  proyecto. Solo librería estándar.
- `src/application/` contiene `ports.py` (puertos secundarios como `typing.Protocol`) y
  `services.py` (`IncidentService`). Solo depende de la librería estándar y de `src.domain`.
- `src/adapters/inbound/` (FastAPI, Typer y el servidor MCP `mcp_server.py`) MUST delegar en
  `IncidentService` y MUST NOT importar drivers, SDKs de IA ni adaptadores concretos; obtiene el
  servicio armado con `src.adapters.outbound.factory.create_incident_service()`.
- El servidor MCP usa transporte stdio: MUST NOT escribir en stdout; los diagnósticos van a
  `sys.stderr`.
- `src/adapters/outbound/` implementa los puertos y es intercambiable; el motor se elige con
  `DATABASE_URL`.

Razón: permite agregar interfaces y motores sin tocar las reglas de negocio.

### III. Paridad entre adaptadores primarios

Toda capacidad expuesta por REST MUST estar disponible por CLI y por MCP invocando el mismo
método de `IncidentService`, con el mismo resultado. Los errores de validación se traducen a
`422` en HTTP, a código de salida `1` en CLI y a un error controlado (`ToolError` con `[422]`)
en MCP.

Razón: soporte usa la terminal, el frontend la API y los asistentes de IA el servidor MCP; deben
ver lo mismo.

### IV. Persistencia dual SQLite/PostgreSQL sin ORM y SQL explícito (ADR-001, ADR-004)

- Motores permitidos: SQLite con `sqlite3` estándar (desarrollo local y pruebas) y PostgreSQL con
  `psycopg[binary]` (producción en contenedores, con la extensión pgvector para el índice
  semántico). No se permiten ORMs.
- El motor se elige solo por `DATABASE_URL`: `postgresql://...` → adaptador PostgreSQL;
  `sqlite:///...` o variable ausente (por defecto `sqlite:///:memory:`) → adaptador SQLite.
- Ambos adaptadores MUST implementar `IncidentRepositoryPort` completo y devolver los mismos
  resultados; las fechas se guardan como TEXT ISO 8601 en los dos motores.
- Todo SQL MUST ser parametrizado (`?` en SQLite, `%s` en psycopg); nunca se concatenan
  entradas del usuario.
- Las consultas de listados MUST resolverse en SQL (joins e índices), sin cargar tablas completas
  en memoria ni ejecutar consultas N+1.
- `check_health()` MUST ejecutar una consulta real (`SELECT 1`) contra el motor configurado.
- Otro motor, un ORM o un cambio de topología requieren un ADR nuevo.

Razón: producción necesita una base dedicada y persistente, y las pruebas deben seguir corriendo
con `uv sync` y sin servicios externos.

### V. Especificación BDD y verificación determinista (NON-NEGOTIABLE)

- Cada hito se especifica con escenarios `Given / When / Then` en lenguaje de negocio antes de
  escribir código.
- Cada escenario MUST tener una prueba automatizada `test_bdd_*` en `tests/`.
- Un hito se acepta solo si `uv run ruff check src/ evals/ tests/` termina en
  `All checks passed!` y `uv run pytest -v` pasa al 100 %.

Razón: la salida de herramientas deterministas, no la opinión del agente, decide si algo está
terminado.

### VI. IA detrás de puertos con respaldo determinista (ADR-005)

- Todo clasificador o detector basado en IA (LLM, embeddings, grafos de LangGraph) MUST residir
  en `src/adapters/outbound/` e implementar un puerto de `src/application/ports.py`
  (`TriageClassifierPort`, `DuplicateDetectorPort`, `IncidentSemanticSearchPort`).
- Cada uno MUST tener un respaldo determinista automático (`RuleBasedTriageClassifier`,
  `HeuristicDuplicateDetector`) ante falta de `GEMINI_API_KEY`, error, timeout, cuota agotada o
  salida fuera de los literales válidos (`SeverityLevel`, `TeamName`). El servicio nunca deja de
  responder por causa del proveedor de IA.
- Las respuestas MUST indicar qué estrategia produjo el resultado (`strategy`,
  `duplicate_strategy`) en REST, CLI y MCP.
- Las pruebas automatizadas de componentes con IA MUST ser 100 % offline, con dobles de prueba
  (LLM falso determinista e índice semántico en memoria). Las pruebas contra Gemini o pgvector
  reales son opcionales y se activan por variable de entorno.
- Las credenciales de IA llegan solo por entorno (`.env` ignorado por git, `{env:...}` en
  `opencode.json`).

Razón: la IA mejora la comprensión de reportes parafraseados, pero un proveedor gratuito puede
fallar; el triaje es una función crítica que debe seguir disponible.

### VII. Evaluación sistemática de agentes fuera del núcleo (ADR-006)

- Todo código de evaluación MUST vivir en `evals/`, fuera de `src/`. `evals/` puede importar
  adaptadores de `src/adapters/outbound/` para armar lo que mide; nada de `src/` importa `evals/`.
- `mlflow` MUST seguir prohibido por Ruff (`TID251`) en `src/domain/`, `src/application/` y
  `src/adapters/inbound/`.
- Las evaluaciones MUST correr contra contenedores dedicados del perfil `eval` de
  `docker-compose.yml` (`db-eval` en `:5433` y `mlflow` en `:5000`) y MUST NOT alterar la base
  operativa `db`. `EVAL_DATABASE_URL` se valida antes de conectarse: esquema PostgreSQL, nombre de
  base terminado en `_eval` y distinta de `DATABASE_URL`.
- Toda evaluación de un agente MUST combinar scorers deterministas sobre el contrato estructurado
  (campos exactos, literales del dominio, `strategy`) con un juez LLM parametrizado por
  `GEMINI_JUDGE_MODEL`, distinto de `GEMINI_MODEL` y con `generate_rationale_first=True`.
- Cada suite MUST tener pruebas 100 % offline en `tests/` (sin Gemini, Docker ni servidor MLflow)
  y MUST auditarse periódicamente contra veredictos humanos (matriz de confusión Humano-vs-Juez).

Razón: las pruebas con dobles verifican el cableado, pero no la calidad real del agente. Medir
con casos de referencia permite comparar contra el baseline y detectar regresiones sin acoplar el
negocio a la herramienta de evaluación ni arriesgar los datos reales.

### VIII. Seguridad en las fronteras y compuertas de calidad (ADR-007)

- La lógica de prompts y guardrails MUST vivir en `src/adapters/outbound/agent_guardrails.py`;
  el dominio sigue sin saber nada de modelos.
- Todo contenido externo (reportes, incidentes recuperados de pgvector, textos devueltos por MCP)
  MUST llegar al modelo delimitado (`<untrusted_...>`) o marcado como no confiable
  (`untrusted_content_warning`), y las decisiones críticas MUST tener un piso determinista
  después del modelo.
- Mínimo privilegio por defecto: MCP puede correr en solo lectura (`INCIDENTOPS_MCP_READONLY`), la
  API acepta `INCIDENTOPS_API_KEY`, los errores 500 no muestran detalles internos y el contenedor
  corre sin root.
- CI MUST pasar `ruff check src/ evals/ tests/`, `ruff check --select S src/` y `pytest` con
  cobertura >= 80 % sobre `src/domain` y `src/application`.

Razón: los agentes leen texto que escribe cualquiera; si no lo tratamos como dato, cualquiera
puede cambiar una severidad.

## Restricciones técnicas

- Python >= 3.10 gestionado con `uv`. Dependencias nuevas solo si una especificación las justifica.
- REST: FastAPI + Pydantic v2. CLI: Typer. MCP: SDK oficial `mcp` v2 (`MCPServer`, stdio).
  Agentes: LangGraph + `langchain-google-genai` (Gemini). Pruebas: `pytest` con `TestClient` y
  `CliRunner`.
- Runtime de producción (ADR-004): Docker Compose con dos servicios, `api` (imagen
  `python:3.12-slim` con `uv`) y `db` (`pgvector/pgvector:pg16` con volumen persistente). Las
  credenciales llegan por variables de entorno, nunca escritas en el código.
- Análisis estático: Ruff con `flake8-tidy-imports` (`TID251` banned-api y `TID252`
  ban-relative-imports) y `ruff.toml` jerárquicos por capa que bloquean `mcp`, `langgraph`,
  `langchain_*` y `pgvector` fuera de los adaptadores que los usan, y `mlflow` en todo el núcleo.
  El análisis cubre `uv run ruff check src/ evals/ tests/`.
- Evaluación (ADR-006): MLflow 3 (`mlflow.genai.evaluate`, `@scorer`, `make_judge` con
  `gemini:/<modelo>`), servidor `ghcr.io/mlflow/mlflow:v3.18.0` y base `db-eval`
  (`pgvector/pgvector:pg16`) bajo `profiles: ["eval"]`.
- Las fechas se evalúan en hora local del negocio (Colombia, UTC-5). La normalización de fechas
  con y sin zona horaria es una regla de dominio y vive en `src/domain/sla_calculator.py`; los
  adaptadores solo parsean ISO 8601.

## Flujo de trabajo

1. Decisión estructural → ADR en `docs/adr/` (plantilla MADR `000-template.md`, skill
   `adr-writer`).
2. ADR aceptado → actualización de esta Constitución.
3. Hito → `/speckit.specify` → `/speckit.clarify` → `/speckit.plan` → `/speckit.tasks` →
   `/speckit.analyze` → `/speckit.implement`.
4. Cierre → `ruff` + `pytest` en verde y `AGENTS.md` actualizado si cambian estructura o comandos.

## Governance

- Esta Constitución prevalece sobre specs, planes y tareas. Un plan que la contradiga se corrige
  antes de implementar.
- Las enmiendas se hacen con `/speckit.constitution` y deben citar el ADR que las motiva.
- Versionado semántico: MAJOR si se elimina o redefine un principio; MINOR si se agrega uno o se
  amplía de forma material; PATCH para aclaraciones.
- `/speckit.analyze` revisa la consistencia de cada hito contra estos principios antes de
  `/speckit.implement`.
- La guía operativa (estructura y comandos) vive en `AGENTS.md`; la versión manual previa está en
  `docs/constitution.md`.

**Version**: 2.2.0 | **Ratified**: 2026-11-23 | **Last Amended**: 2026-12-10
