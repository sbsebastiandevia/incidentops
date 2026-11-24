---
name: hexagonal-architecture
description: Reglas de capas e imports de la Arquitectura Hexagonal de IncidentOps (domain, application, adapters inbound/outbound) y su validación con Ruff. Usar al planificar o escribir código en src/, al crear rutas FastAPI, comandos Typer o repositorios, o cuando ruff check reporte TID251/TID252.
---

# Arquitectura Hexagonal en IncidentOps

Antes de crear o mover código en `src/`, ubica el cambio en una capa y respeta sus imports.

## Qué puede importar cada capa

| Capa | Puede importar | No puede importar |
| :--- | :--- | :--- |
| `src/domain/` | Librería estándar | FastAPI, Pydantic, Typer, uvicorn, `sqlite3`, `psycopg`, ORMs, `src.application`, `src.adapters` |
| `src/application/` | Librería estándar, `src.domain` | Frameworks web/CLI, drivers de BD, `src.adapters` |
| `src/adapters/inbound/` | `src.application`, `src.domain` (tipos), FastAPI, Pydantic, Typer, `src.adapters.outbound.factory` | `sqlite3`, `psycopg`, repositorios concretos (`sqlite_repository`, `postgres_repository`) |
| `src/adapters/outbound/` | `src.application.ports`, `src.domain`, drivers de BD | `src.adapters.inbound` |

## Reglas

1. Las reglas de triaje y SLA solo existen en `src/domain/`. Si un adaptador necesita una regla,
   la pide a `IncidentService`.
2. Cada caso de uso es un método de `IncidentService` en `src/application/services.py`.
3. Los puertos secundarios son `typing.Protocol` en `src/application/ports.py`. Un repositorio
   nuevo implementa `IncidentRepositoryPort` completo; no se le agregan métodos públicos que el
   servicio no use.
4. **Paridad**: si agregas una ruta REST, agrega el subcomando CLI que llama al mismo método del
   servicio, y viceversa. Errores de validación: `422` en HTTP y código `1` en CLI.
5. Los adaptadores primarios obtienen el repositorio con
   `src.adapters.outbound.factory.create_repository(DATABASE_URL)`; nunca instancian uno concreto.
6. Los esquemas Pydantic viven en `src/adapters/inbound/api/schemas.py` y solo traducen datos.
7. Imports siempre absolutos (`from src.domain.models import ...`); nada de `from ..x import y`.

## Validación estática

La configuración está en `pyproject.toml` (`select = ["E4", "E7", "E9", "F", "TID"]`,
`ban-relative-imports = "parents"`) y en `ruff.toml` jerárquicos con `extend` en
`src/domain/`, `src/application/` y `src/adapters/inbound/`, que declaran `banned-api` (TID251).

```bash
uv run ruff check src/
```

Si aparece `TID251`, no silencies la regla: mueve el código a la capa correcta o pasa por el
servicio o la factory.
