# Constitución de IncidentOps

Principios que todo hito debe respetar. Cambiar uno de ellos exige un ADR previo en `docs/adr/`.
Fuentes: `docs/ROADMAP.md`, `ADR-001` (persistencia), `ADR-002` (SLA en horario hábil) y
`ADR-003` (arquitectura hexagonal).

## 1. Dominio determinista único

- Las reglas de negocio existen una sola vez, en `src/domain/`. Ningún adaptador las reimplementa.
- **Triaje**: tabla de reglas ordenadas; la severidad depende del impacto, no de palabras de
  urgencia ("hoy", "urgente"). Mismo texto, mismo resultado.
- **Severidades y SLA**:

  | Severidad | Tiempo máximo | Reloj |
  | :--- | :--- | :--- |
  | P0 | 60 min | 24/7 |
  | P1 | 240 min | 24/7 |
  | P2 | 480 min | Hábil, L-V 08:00-18:00 |
  | P3 | 1440 min | Hábil, L-V 08:00-18:00 |

- **Escalamiento**: un incidente sin resolver escala al consumir el 75 % de su SLA y sigue
  escalando después de incumplirlo.
- **Equipos válidos**: `Backend-Core`, `Platform-SRE`, `Data-DBA`, `Security-IAM`.
- **Estados**: `OPEN`, `IN_PROGRESS`, `ESCALATION_REQUIRED`, `RESOLVED`.
- **Clave de duplicados**: `<componente>:<síntoma>`, la calcula solo el motor de triaje.

## 2. Arquitectura Hexagonal (ADR-003)

- `src/domain/`: modelos, triaje y SLA en Python puro. Sin imports de frameworks, HTTP, BD ni de
  otras capas del proyecto.
- `src/application/`: casos de uso en `IncidentService` y puertos secundarios como
  `typing.Protocol`. Solo depende de la librería estándar y de `src.domain`.
- `src/adapters/inbound/`: API REST y CLI. Siempre delegan en `IncidentService`; queda abierta la
  puerta a un adaptador MCP sin duplicar lógica.
- `src/adapters/outbound/`: implementaciones intercambiables de los puertos de persistencia.

## 3. Gobernanza técnica y calidad

- Python >= 3.10 gestionado con `uv`; las dependencias se agregan solo cuando una especificación
  las justifica.
- REST con FastAPI + Pydantic v2; CLI con Typer.
- Persistencia con `sqlite3` estándar, sin ORMs (ADR-001). Otro motor requiere su propio ADR.
- Cada hito se especifica con escenarios BDD (`Given / When / Then`) y se acepta solo con sus
  pruebas automatizadas en `pytest` pasando.
