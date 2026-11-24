# Bitácora de Desarrollo Guiado por Especificaciones — Semana 2 (`SDD_LOG.md`)

**Estudiante(s)**: `Sebastián Morales (Grupo 4, ISIA)`

**Fecha**: `2026-11-23`

**Modelos Utilizados en OpenCode (Plan/Razonamiento vs. Build/Implementación)**: `No usé OpenCode como harness. Todo el flujo lo ejecutó Kiro (IDE agéntico) en modo Autopilot con selección automática de modelo ("Auto"), un solo agente para clarify/plan/analyze e implement. OpenCode 1.19.6 quedó instalado y "specify init --here --integration opencode" generó los comandos .opencode/commands/speckit.*.md; Kiro los siguió como guion y ejecutó los scripts reales de Spec Kit (check-prerequisites.ps1, setup-plan.ps1).`

---

## 1. Elicitación con `/speckit.clarify` y Auditoría con `/speckit.analyze`

### 1.1 Feature `003-incident-lifecycle-sla`

- **Ambigüedades y casos borde detectados con `/speckit.clarify`**:
  1. *Qué es "equivalente"*. El requerimiento decía "avisar si ya había otro equivalente abierto" sin definir ninguna de las dos palabras. Quedó como: misma `duplicate_group_key` y estado `OPEN`, `IN_PROGRESS` o `ESCALATION_REQUIRED`, excluyendo `RESOLVED` y el propio incidente. Sin esto, el escenario 2 (ignorar resueltos) no se podía escribir.
  2. *Obligatorios vs. opcionales y sus valores por defecto*: `title` y `raw_text` obligatorios (vacío o solo espacios → 422 / código 1); `incident_id` autogenerado `INC-<HEX8>`, `created_at` = ahora, `status` = `OPEN`.
  3. *Identificador repetido*. La primera versión del spec no decía nada. Se decidió upsert y no error, para que coincidiera con el `INSERT ... ON CONFLICT DO UPDATE` que pedía el hito 004, y se dejó explícito que un incidente no es duplicado de sí mismo.
  4. *Errores de la auditoría de SLA*: ID inexistente → 404; `reference_time` anterior a `created_at` → 422. El dominio ya lanzaba `ValueError` en ese caso; faltaba decidir cómo se traduce en cada adaptador.
  5. *Fechas con zona horaria*. Este caso borde salió al pensar en el escenario 3. Si el cliente manda `2026-11-09T14:00:00Z` y el incidente se guardó sin zona, Python lanza `TypeError` al compararlas. Se fijó la hora del negocio en Colombia (UTC-5) y se probó que `14:00Z` da los mismos 120 minutos que `09:00` local.
- **Hallazgos o validaciones de `/speckit.analyze` antes de implementar**: el hallazgo más útil fue un conflicto **CRÍTICO** con la Constitución. La v1.0.0 decía "los adaptadores normalizan las fechas antes de llegar al dominio", mientras el plan (y el enunciado del taller) ponía la normalización en `src/domain/sla_calculator.py`. El comando `analyze` no deja "reinterpretar" un principio, así que lo resolví con una enmienda explícita (**v1.0.1**, PATCH): la zona horaria del negocio es una regla de dominio y los adaptadores solo parsean ISO 8601. El segundo hallazgo fue de cobertura (MEDIUM): el caso borde "estado inválido" no tenía prueba, y se amplió la tarea T007. Los 8 FR quedaron con al menos una tarea.

### 1.2 Feature `004-postgres-container-runtime`

- **Ambigüedades y RNF aclarados antes de diseñar PostgreSQL/Compose**:
  1. *Qué significa "chequeo real de salud"*: un `SELECT 1` contra la base configurada, no un "el proceso está vivo". Se acordaron los cuerpos exactos `{"status":"ok","database":"connected"}` (200) y `{"status":"error","database":"unavailable"}` (503), y el comando `health` con código 0 / 1.
  2. *Arranque sin base disponible (disponibilidad)*: si el repositorio se conectara en el constructor, una base caída tumbaría la API al arrancar y `/health` nunca llegaría a responder 503. Por eso el adaptador PostgreSQL abre una conexión corta por operación y crea el esquema de forma perezosa. La prueba `test_crear_repositorio_postgres_no_se_conecta_hasta_usarlo` lo verifica contra un puerto cerrado.
  3. *Orden de arranque y persistencia (NFR-002, NFR-003)*: `api` depende de `db` con `condition: service_healthy` (`pg_isready`), y los datos viven en el volumen con nombre `pgdata`, que sobrevive a `down`/`up`.
  4. *Las pruebas no requieren Docker (NFR-005)*: toda la suite corre sobre SQLite en 6.5 s. La prueba contra PostgreSQL real existe, pero solo se activa con `TEST_POSTGRES_URL`.
  5. *Seguridad (NFR-004)*: credenciales por variables de entorno con valores de desarrollo sobreescribibles, imagen con usuario sin privilegios (`USER incidentops`) y SQL parametrizado con `%s`. `analyze` marcó como LOW las credenciales por defecto en `docker-compose.yml`; las acepté porque son de desarrollo y se pueden sobreescribir, y lo dejé anotado en el propio archivo.

---

## 2. Comparación Crítica: SDD Manual (Iteración 1) vs. GitHub Spec Kit (Iteración 2 y Retos)

| Dimensión Comparada | SDD Manual (Iteración 1: `001`) | GitHub Spec Kit (Iteración 2 y Retos: `002`–`004`) |
| :--- | :--- | :--- |
| **Separación *QUÉ* vs. *CÓMO* vs. *TAREAS*** | Un solo archivo (`specs/001-triage-endpoint-manual.md`) mezcla el requerimiento, la ruta HTTP, el código 422 y la clave de duplicados. El plan y las tareas quedaron solo en la conversación y no hay rastro versionado de qué se decidió implementar ni en qué orden. | `spec.md` (historias y escenarios), `plan.md` (archivos, SQL, Constitution Check) y `tasks.md` (orden y dependencias) están separados y versionados en commits distintos, así que se ve qué se planeó antes de implementar. La separación no es perfecta: en 004 la tecnología **es** el requisito, y dejé dos ítems del checklist sin marcar a propósito. |
| **Gestión de ambigüedades (`/speckit.clarify`)** | Las preguntas dependieron de que yo pidiera "hazme preguntas antes de escribir". Nada me obligaba a cubrir casos borde, y el caso de entradas vacías salió solo porque la práctica lo sugería. | `clarify` recorre una taxonomía fija (alcance, datos, errores, no funcionales) y deja un registro `Q → A` dentro del spec. En 003 encontró el caso del ID repetido, que no estaba en el enunciado. Su límite: solo pregunta por lo que está escrito. El caso de la zona horaria salió al implementar el escenario 3, no del cuestionario. |
| **Consistencia contra la Constitución (`/speckit.analyze`)** | No hubo ninguna verificación automática entre `docs/constitution.md`, la spec y el plan. Si el plan hubiera violado una regla, solo lo habría notado al revisar a mano. | `analyze` trata cualquier choque con la Constitución como CRÍTICO. En 003 detectó la contradicción sobre dónde se normalizan las fechas y obligó a enmendar la Constitución (v1.0.1) en vez de ignorarla. En 002 y 004 encontró huecos de cobertura (SC-003 y NFR-005 sin tarea). Es una revisión hecha por IA, no por una herramienta determinista, y lo que de verdad cierra el ciclo es `ruff` + `pytest`. |
| **Riesgo de verbosidad / exceso de Markdown** | Bajo: un archivo de unas 60 líneas por hito. El riesgo opuesto es quedarse corto, porque el plan no quedó escrito. | Alto si se usa todo: las plantillas proponen `research.md`, `data-model.md`, `quickstart.md`, `contracts/` y checklists. Decidí no generar los cuatro primeros porque habrían repetido lo que ya dice `plan.md`, y mantuve cada `tasks.md` en unas 15 tareas. Aun así, cada hito suma 4 archivos. |

- **Análisis basado en MartinFowler.com (Birgitta Böckeler)**:
  1. **Nivel**: Böckeler distingue *spec-first* (la spec guía la tarea), *spec-anchored* (la spec se conserva y se usa para mantener la funcionalidad) y *spec-as-source* (solo se edita la spec y el código se genera). Ubico IncidentOps en **spec-first con anclaje parcial**. Las specs se conservan en `specs/` y cada hito las cita, pero no regeneramos código desde ellas (no es *spec-as-source*), y el anclaje no es automático. La prueba: el hito 003 cambió el comportamiento del resumen del 002 (ahora responde 422 si el instante de referencia es anterior a algún incidente) y nadie actualizó `specs/002/spec.md` hasta que lo noté al escribir esta bitácora. Lo que sí está anclado de forma determinista son los escenarios, porque cada uno tiene su `test_bdd_*`; si la spec y el código divergen en algo cubierto, `pytest` falla. Coincide con lo que ella observa de Spec Kit: trata la spec como algo que vive lo que dura un cambio, más que lo que dura la funcionalidad.
  2. **Evitar "montañas de Markdown"**: `docs/ROADMAP.md` es una tabla de 4 filas sin rutas ni librerías. No generé `research.md`, `data-model.md`, `quickstart.md` ni `contracts/`. En `clarify` me limité a las preguntas que cambiaban pruebas o diseño (4 a 5 por hito). En `plan` incluí solo archivos, SQL y decisiones no obvias, como el `check_same_thread=False` o el esquema perezoso. Las tareas se escribieron sin marcar, se commitearon y se marcaron después de implementar. La defensa principal fue no aprobar nada por su texto: cada hito se aceptó solo con `ruff` en verde y `pytest` al 100 %. Un caso concreto: el primer benchmark de 002 daba 2.50 ms frente a 34.25 ms de la Semana 1 y parecía una mejora de 13x. Al revisar el código vi que el nuevo solo medía el SQL, mientras el viejo también calculaba el SLA de cada fila. Medido en igualdad, y en el mismo equipo, el resultado fue **11.68 ms frente a 34.66 ms (unas 3x)**, y ese es el número que reporto.

---

## 3. *Commands* vs. *Agent Skills*, Arquitectura Hexagonal, ADRs y Uso de *Reasoning*

- **Diferencia entre *Commands* (`/speckit.*`) y *Agent Skills* (`hexagonal-architecture`, `bdd-acceptance`, `adr-writer`)**: un *command* es un flujo que el humano invoca de forma explícita y en un momento concreto. `/speckit.plan` corre los scripts de Spec Kit, copia la plantilla y deja `plan.md`; no se ejecuta solo. Una *skill* es conocimiento que el agente carga cuando la tarea lo necesita. OpenCode indexa al inicio solo el `name` y la `description` del frontmatter de cada `SKILL.md` y carga el cuerpo completo cuando la tarea coincide con la descripción. Por eso las tres descripciones dicen *cuándo* usarse ("al escribir código en `src/`", "al crear `tests/test_spec_*.py`", "antes de cambiar la Constitución"), y por eso las reglas largas de capas o de ADRs no viven en `AGENTS.md`, que se carga en cada turno. En este repositorio las skills las leyó Kiro como instrucciones; el mecanismo de carga bajo demanda es el de OpenCode descrito arriba.
  **Orden causal ADR → Constitución → Hito**: la Constitución adopta decisiones que ya fueron analizadas, no las impone. En clase, ADR-003 comparó capas tradicionales con hexagonal antes de que `docs/constitution.md` declarara la hexagonal como regla. En el Reto 2, la Constitución v1.0.1 todavía decía "solo `sqlite3`". Si hubiera especificado el 004 antes de emitir ADR-004 y la v1.1.0, `/speckit.analyze` habría marcado `psycopg` como violación CRÍTICA, con razón. El orden real quedó en la historia de git: `161e1ba` (skill + ADR-004) → `2869ba6` (Constitución v1.1.0) → `ab296f5` (spec 004). ADR-004 no edita ADR-001: lo reemplaza parcialmente desde su campo *Reemplaza a*, porque los ADRs son append-only.
- **Valor de la Arquitectura Hexagonal**: `IncidentService` es el único punto de entrada. FastAPI y Typer son traducciones finas de él, y por eso la paridad REST/CLI salió casi gratis en los cuatro hitos (las pruebas CLI repiten los mismos números que las de la API). El mejor ejemplo es el hito 004: agregar PostgreSQL no tocó ni una línea de `src/domain/` ni de los casos de uso. Bastó un archivo nuevo (`postgres_repository.py`) que implementa `IncidentRepositoryPort` y dos líneas en `factory.py`. Ruff (`TID251`) impide que un adaptador primario importe `sqlite3`, `psycopg` o un repositorio concreto; lo comprobé con importaciones de prueba que el linter rechazó en las tres capas. También queda preparado un adaptador MCP: sería un tercer adaptador inbound que llame a los mismos métodos del servicio. El costo real fue mapear entre dataclasses y esquemas Pydantic en cada endpoint.
- **Uso intencional de *Reasoning / Extended Thinking* en OpenCode**: no alterné modelos. Kiro usó su selección automática para todo el flujo, así que no puedo comparar con datos un modelo de razonamiento contra uno rápido. Sí puedo decir dónde hizo falta razonar y dónde no. Las decisiones que más valieron salieron de pensar contra la Constitución y el código existente:
  - el conflicto sobre la normalización de fechas (`analyze`);
  - la comparabilidad del benchmark;
  - la zona horaria del negocio;
  - el esquema perezoso para que `/health` pueda devolver 503 (`clarify`/`plan`).

  Esas son las fases donde usaría un modelo con razonamiento extendido. `/speckit.implement` fue mecánico una vez fijado el plan: el hito 003 pasó 23/23 pruebas en el primer intento. Ahí un modelo rápido habría bastado, siempre que `ruff` y `pytest` sigan decidiendo si el trabajo está terminado.

---

## 4. Evidencia de Verificación Determinista

Todas las salidas son de una ejecución real en Windows 11, Python 3.12.16 y `uv` 0.13.9, el 2026-11-23, desde la raíz del repositorio.

- **Análisis estático de fronteras hexagonales (`uv run ruff check src/`)**:

```text
$ uv run ruff check src/
All checks passed!
```

- **Salida completa de `uv run pytest -v`**:

```text
$ uv run pytest -v
============================= test session starts =============================
platform win32 -- Python 3.12.16, pytest-9.2.0, pluggy-1.7.0 -- C:\Users\Usuario\Downloads\Diplomado Devops IA\Diplomado Devops IA\incidentops\.venv\Scripts\python.exe
cachedir: .pytest_cache
rootdir: C:\Users\Usuario\Downloads\Diplomado Devops IA\Diplomado Devops IA\incidentops
configfile: pyproject.toml
testpaths: tests
plugins: anyio-4.16.0
collecting ... collected 37 items

tests/test_spec_001_triage.py::test_bdd_caida_pasarela_de_pagos_es_p0 PASSED [  2%]
tests/test_spec_001_triage.py::test_bdd_cuenta_bloqueada_con_hoy_no_sube_a_p0 PASSED [  5%]
tests/test_spec_001_triage.py::test_bdd_entradas_vacias_devuelven_422[payload0] PASSED [  8%]
tests/test_spec_001_triage.py::test_bdd_entradas_vacias_devuelven_422[payload1] PASSED [ 10%]
tests/test_spec_001_triage.py::test_bdd_entradas_vacias_devuelven_422[payload2] PASSED [ 13%]
tests/test_spec_001_triage.py::test_bdd_cli_triage_entrega_el_mismo_resultado PASSED [ 16%]
tests/test_spec_001_triage.py::test_bdd_cli_triage_con_texto_vacio_sale_con_codigo_1 PASSED [ 18%]
tests/test_spec_002_summary.py::test_bdd_resumen_global_excluye_resueltos PASSED [ 21%]
tests/test_spec_002_summary.py::test_bdd_resumen_filtrado_por_componente PASSED [ 24%]
tests/test_spec_002_summary.py::test_bdd_resumen_vacio_devuelve_ceros PASSED [ 27%]
tests/test_spec_002_summary.py::test_bdd_cli_summary_devuelve_los_mismos_totales PASSED [ 29%]
tests/test_spec_002_summary.py::test_bdd_cli_summary_con_fecha_invalida_sale_con_codigo_1 PASSED [ 32%]
tests/test_spec_002_summary.py::test_sqlite_cumple_incident_repository_port PASSED [ 35%]
tests/test_spec_003_lifecycle_sla.py::test_bdd_registro_inicial_sin_duplicados PASSED [ 37%]
tests/test_spec_003_lifecycle_sla.py::test_bdd_duplicado_abierto_ignora_resueltos PASSED [ 40%]
tests/test_spec_003_lifecycle_sla.py::test_bdd_registro_con_datos_invalidos_devuelve_422[payload0] PASSED [ 43%]
tests/test_spec_003_lifecycle_sla.py::test_bdd_registro_con_datos_invalidos_devuelve_422[payload1] PASSED [ 45%]
tests/test_spec_003_lifecycle_sla.py::test_bdd_registro_con_datos_invalidos_devuelve_422[payload2] PASSED [ 48%]
tests/test_spec_003_lifecycle_sla.py::test_bdd_sla_p2_cruza_fin_de_semana PASSED [ 51%]
tests/test_spec_003_lifecycle_sla.py::test_bdd_sla_inexistente_404_y_referencia_anterior_422 PASSED [ 54%]
tests/test_spec_003_lifecycle_sla.py::test_sla_con_zona_horaria_se_normaliza_a_hora_del_negocio PASSED [ 56%]
tests/test_spec_003_lifecycle_sla.py::test_bdd_cli_create_y_sla_entregan_el_mismo_resultado PASSED [ 59%]
tests/test_spec_003_lifecycle_sla.py::test_bdd_cli_errores_salen_con_codigo_1 PASSED [ 62%]
tests/test_spec_004_runtime_health.py::test_bdd_health_con_base_disponible_responde_ok PASSED [ 64%]
tests/test_spec_004_runtime_health.py::test_bdd_cli_health_con_base_disponible_sale_con_codigo_0 PASSED [ 67%]
tests/test_spec_004_runtime_health.py::test_bdd_health_con_base_caida_responde_503 PASSED [ 70%]
tests/test_spec_004_runtime_health.py::test_bdd_cli_health_con_postgres_inalcanzable_sale_con_codigo_1 PASSED [ 72%]
tests/test_spec_004_runtime_health.py::test_bdd_database_url_elige_el_adaptador[postgresql://incidentops:secreto@db:5432/incidentops-PostgresIncidentRepository] PASSED [ 75%]
tests/test_spec_004_runtime_health.py::test_bdd_database_url_elige_el_adaptador[postgres://incidentops:secreto@db:5432/incidentops-PostgresIncidentRepository] PASSED [ 78%]
tests/test_spec_004_runtime_health.py::test_bdd_database_url_elige_el_adaptador[sqlite:///:memory:-SQLiteIncidentRepository] PASSED [ 81%]
tests/test_spec_004_runtime_health.py::test_bdd_database_url_elige_el_adaptador[None-SQLiteIncidentRepository] PASSED [ 83%]
tests/test_spec_004_runtime_health.py::test_bdd_database_url_elige_el_adaptador[-SQLiteIncidentRepository] PASSED [ 86%]
tests/test_spec_004_runtime_health.py::test_bdd_sqlite_en_archivo_por_database_url PASSED [ 89%]
tests/test_spec_004_runtime_health.py::test_database_url_no_soportada_falla_con_mensaje_claro PASSED [ 91%]
tests/test_spec_004_runtime_health.py::test_crear_repositorio_postgres_no_se_conecta_hasta_usarlo PASSED [ 94%]
tests/test_spec_004_runtime_health.py::test_bdd_archivos_de_contenedores_definen_db_y_api PASSED [ 97%]
tests/test_spec_004_runtime_health.py::test_postgres_real_mismo_comportamiento_que_sqlite SKIPPED [100%]

============================== warnings summary ===============================
.venv\Lib\site-packages\fastapi\testclient.py:1
  C:\Users\Usuario\Downloads\Diplomado Devops IA\Diplomado Devops IA\incidentops\.venv\Lib\site-packages\fastapi\testclient.py:1: StarletteDeprecationWarning: Using `httpx` with `starlette.testclient` is deprecated; install `httpx2` instead.
    from starlette.testclient import TestClient as TestClient  # noqa

-- Docs: https://docs.pytest.org/en/stable/how-to/capture-warnings.html
================== 36 passed, 1 skipped, 1 warning in 6.49s ===================
```

  Las 36 pruebas ejecutadas pasan. La omitida (`SKIPPED`) es la integración contra PostgreSQL real: se activa con `TEST_POSTGRES_URL` y en este equipo no había un servidor PostgreSQL disponible (ver la nota de Docker abajo).

- **Evidencia de CLI Typer y containerización (`docker compose config` / `docker compose up --build`)**:

```text
$ uv run python -m src.adapters.inbound.cli health
{
  "status": "ok",
  "database": "connected"
}

$ uv run python -m src.adapters.inbound.cli triage --incident-id INC-1001 --raw-text "HTTP 502 Bad Gateway en pasarela de pagos"
{
  "incident_id": "INC-1001",
  "severity": "P0",
  "component": "payments-gateway",
  "rationale": "Caída de la pasarela de pagos: ningún comercio puede cobrar (impacto de negocio total).",
  "recommended_team": "Backend-Core",
  "duplicate_group_key": "payments-gateway:http-502-outage",
  "consistency_ratio": 1.0
}

# Con DATABASE_URL=sqlite:///./evidencia.db para que los comandos compartan datos
$ uv run python -m src.adapters.inbound.cli create --incident-id INC-3100 --title "Dashboard lento" --raw-text "El dashboard de reportes tarda 5 segundos en cargar" --created-at 2026-11-06T17:00:00
{
  "incident_id": "INC-3100",
  "title": "Dashboard lento",
  "status": "OPEN",
  "created_at": "2026-11-06T17:00:00",
  "severity": "P2",
  "component": "reporting-api",
  "recommended_team": "Backend-Core",
  "duplicate_group_key": "reporting-api:slow-response",
  "rationale": "Lentitud sostenida sin errores: degradación de rendimiento que afecta a varios usuarios.",
  "is_duplicate": false,
  "duplicate_of": []
}

$ uv run python -m src.adapters.inbound.cli sla --incident-id INC-3100 --reference-time 2026-11-09T09:00:00
{
  "incident_id": "INC-3100",
  "severity": "P2",
  "elapsed_minutes": 120,
  "allowed_minutes": 480,
  "remaining_minutes": 360,
  "is_breached": false,
  "requires_escalation": false
}

$ uv run python -m src.adapters.inbound.cli create --incident-id INC-3101 --title "Caida de pagos" --raw-text "HTTP 502 Bad Gateway en pasarela de pagos" --created-at 2026-11-09T08:00:00
{ ... "severity": "P0", "is_duplicate": false, "duplicate_of": [] }

$ uv run python -m src.adapters.inbound.cli create --incident-id INC-3102 --title "Pagos otra vez" --raw-text "Otra vez cayo la pasarela de cobros con tarjeta, error 502" --created-at 2026-11-09T08:30:00
{
  "incident_id": "INC-3102",
  "title": "Pagos otra vez",
  "status": "OPEN",
  "created_at": "2026-11-09T08:30:00",
  "severity": "P0",
  "component": "payments-gateway",
  "recommended_team": "Backend-Core",
  "duplicate_group_key": "payments-gateway:http-502-outage",
  "rationale": "Caída de la pasarela de pagos: ningún comercio puede cobrar (impacto de negocio total).",
  "is_duplicate": true,
  "duplicate_of": [
    "INC-3101"
  ]
}

$ uv run python -m src.adapters.inbound.cli summary --reference-time 2026-11-09T10:00:00
{
  "reference_time": "2026-11-09T10:00:00",
  "total_active": 3,
  "breached_count": 2,
  "incidents": [
    { "incident_id": "INC-3100", "severity": "P2", "elapsed_minutes": 180, "is_breached": false, "requires_escalation": false, ... },
    { "incident_id": "INC-3101", "severity": "P0", "elapsed_minutes": 120, "is_breached": true,  "requires_escalation": true, ... },
    { "incident_id": "INC-3102", "severity": "P0", "elapsed_minutes": 90,  "is_breached": true,  "requires_escalation": true, ... }
  ]
}

$ docker compose config -q && echo "Compose OK"
Compose OK

$ docker version
request returned 500 Internal Server Error for API route and version http://%2F%2F.%2Fpipe%2FdockerDesktopLinuxEngine/v1.56/version, check if the server supports the requested API version
```

  En el comando `create` de INC-3101 y en `summary` recorté los campos repetidos (`...`) para que la evidencia se pueda leer; el resto de las salidas va completo.

  **Nota sobre `docker compose up --build`**: no lo pude ejecutar en este equipo. Docker Desktop 4.100.1 quedó instalado (cliente 29.9.3), pero el motor no arranca: Docker Desktop reporta *"Virtual Machine Platform is not enabled"* y Windows reporta `VirtualizationFirmwareEnabled: False` (SVM apagado en la BIOS del Ryzen 7 5700G). Por eso, como permite el enunciado, la evidencia de contenedores es `docker compose config` más la suite de pruebas, que incluye la verificación de la estructura de `Dockerfile`, `.dockerignore` y `docker-compose.yml`. La tarea T014 de `specs/004-postgres-container-runtime/tasks.md` (levantar, consultar `/health`, detener `db` y comprobar el 503) queda sin marcar por la misma razón.
