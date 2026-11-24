# ADR-003: Adopción de Arquitectura Hexagonal (Puertos y Adaptadores)

- **Estado**: Aceptado
- **Fecha**: 2026-11-23
- **Autor(es)**: Sebastián Morales (Grupo 4, ISIA)
- **Reemplaza a**: —

---

## 1. Contexto y Problema

Hasta ahora IncidentOps es un conjunto de módulos sueltos en `src/` (triaje, SLA, repositorio)
que se ejecutan como scripts. El roadmap pide exponer la misma lógica por HTTP y por terminal, más
adelante un posible adaptador MCP, y cambiar el motor de base de datos sin reescribir las reglas
de negocio. Si cada interfaz llama directamente a SQLite o reimplementa reglas, el triaje y el SLA
terminarán duplicados y acoplados al framework de turno.

La decisión es cómo organizar el código para que las reglas de dominio sean únicas y las
interfaces y la persistencia se puedan cambiar sin tocarlas.

---

## 2. Opciones Consideradas

1. **Opción A — Arquitectura en capas tradicional acoplada a FastAPI y SQLite**
   (rutas → servicios → acceso a datos, con modelos de FastAPI/Pydantic en todo el código):
   - *Ventajas*: es la estructura más conocida, poco código inicial y rápida de arrancar.
   - *Desventajas*: el dominio depende del framework web y del driver; una CLI tendría que
     levantar FastAPI o duplicar lógica; cambiar de base de datos afecta a los servicios.
2. **Opción B — Arquitectura Hexagonal**: núcleo puro en `src/domain/`, casos de uso y puertos
   (`typing.Protocol`) en `src/application/` con `IncidentService`, y adaptadores en
   `src/adapters/inbound/` (REST, CLI, futuro MCP) y `src/adapters/outbound/` (motores de BD):
   - *Ventajas*: el dominio no conoce frameworks ni BD; todas las interfaces llaman al mismo caso
     de uso; los repositorios se intercambian implementando un puerto; el dominio se prueba sin
     infraestructura.
   - *Desventajas*: más archivos e indirección; hay que mapear entre esquemas de transporte y
     entidades; requiere disciplina para no romper la dirección de dependencias.

---

## 3. Decisión Arquitectónica

Se elige la **Opción B**. El roadmap tiene dos o más interfaces primarias y un cambio de motor
anunciado (H004); el costo de la indirección se paga una vez y evita duplicar reglas en cada
adaptador. Las dependencias apuntan siempre hacia el dominio:

```mermaid
flowchart LR
    subgraph inbound["Adaptadores primarios (src/adapters/inbound)"]
        API["API REST (FastAPI)"]
        CLI["CLI (Typer)"]
        MCP["Futuro MCP"]
    end
    subgraph app["Aplicación (src/application)"]
        SVC["IncidentService"]
        PORT["IncidentRepositoryPort (Protocol)"]
    end
    subgraph domain["Dominio (src/domain)"]
        DOM["Modelos, triaje y SLA"]
    end
    subgraph outbound["Adaptadores secundarios (src/adapters/outbound)"]
        SQLITE["Repositorio SQLite"]
        OTRO["Otros motores"]
    end
    API --> SVC
    CLI --> SVC
    MCP -.-> SVC
    SVC --> DOM
    SVC --> PORT
    SQLITE -. implementa .-> PORT
    OTRO -. implementa .-> PORT
```

---

## 4. Consecuencias y Trade-offs

- **Positivas**: una sola fuente de verdad para triaje y SLA; paridad entre REST y CLI por
  construcción; motores de BD intercambiables; dominio probado sin red ni base de datos.
- **Negativas / Trade-offs**: más capas y mapeos para cambios pequeños; la dirección de
  dependencias debe vigilarse con análisis estático, o se degrada con el tiempo.
