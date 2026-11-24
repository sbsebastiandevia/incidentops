# Constitución de IncidentOps

## Core Principles

### I. Núcleo de dominio determinista y único

Las reglas de negocio viven solo en `src/domain/` (`models.py`, `triage_rules.py`,
`sla_calculator.py`) y ningún adaptador las reimplementa.

- El triaje usa una tabla de reglas ordenadas: el mismo texto MUST producir siempre la misma
  severidad, componente, equipo y clave de duplicados `<componente>:<síntoma>`.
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
- `src/adapters/inbound/` (FastAPI y Typer, y en el futuro adaptadores como MCP) MUST delegar en
  `IncidentService` y MUST NOT importar drivers ni repositorios concretos; obtiene el repositorio
  a través de `src.adapters.outbound.factory`.
- `src/adapters/outbound/` implementa los puertos y es intercambiable; el motor se elige con
  `DATABASE_URL`.

Razón: permite agregar interfaces y motores sin tocar las reglas de negocio.

### III. Paridad entre adaptadores primarios

Toda capacidad expuesta por REST MUST estar disponible por CLI invocando el mismo método de
`IncidentService`, con el mismo resultado. Los errores de validación se traducen a `422` en HTTP
y a código de salida `1` en CLI.

Razón: soporte usa la terminal y el frontend la API; deben ver lo mismo.

### IV. Persistencia dual SQLite/PostgreSQL sin ORM y SQL explícito (ADR-001, ADR-004)

- Motores permitidos: SQLite con `sqlite3` estándar (desarrollo local y pruebas) y PostgreSQL con
  `psycopg[binary]` (producción en contenedores). No se permiten ORMs.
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
- Un hito se acepta solo si `uv run ruff check src/` termina en `All checks passed!` y
  `uv run pytest -v` pasa al 100 %.

Razón: la salida de herramientas deterministas, no la opinión del agente, decide si algo está
terminado.

## Restricciones técnicas

- Python >= 3.10 gestionado con `uv`. Dependencias nuevas solo si una especificación las justifica.
- REST: FastAPI + Pydantic v2. CLI: Typer. Pruebas: `pytest` con `TestClient` y `CliRunner`.
- Runtime de producción (ADR-004): Docker Compose con dos servicios, `api` (imagen
  `python:3.12-slim` con `uv`) y `db` (`postgres:16-alpine` con volumen persistente). Las
  credenciales llegan por variables de entorno, nunca escritas en el código.
- Análisis estático: Ruff con `flake8-tidy-imports` (`TID251` banned-api y `TID252`
  ban-relative-imports) y `ruff.toml` jerárquicos por capa para vigilar las fronteras.
- Las fechas se evalúan en hora local del negocio (Colombia, UTC-5). La normalización de fechas
  con y sin zona horaria es una regla de dominio y vive en `src/domain/sla_calculator.py`; los
  adaptadores solo parsean ISO 8601.

## Flujo de trabajo

1. Decisión estructural → ADR en `docs/adr/` (plantilla MADR `000-template.md`).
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

**Version**: 1.1.0 | **Ratified**: 2026-11-23 | **Last Amended**: 2026-11-23
