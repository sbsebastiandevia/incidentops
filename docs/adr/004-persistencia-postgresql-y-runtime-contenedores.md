# ADR-004: Persistencia dual SQLite/PostgreSQL sin ORM y runtime en contenedores

- **Estado**: Aceptado
- **Fecha**: 2026-11-23
- **Autor(es)**: Sebastián Morales (Grupo 4, ISIA)
- **Reemplaza a**: `ADR-001`, parcialmente: deja de regir la restricción "solo `sqlite3` sin
  dependencias externas" para producción. SQLite embebido se mantiene para desarrollo local y
  pruebas.

---

## 1. Contexto y Problema

Plataforma necesita ejecutar IncidentOps en contenedores, junto a una base de datos relacional
dedicada, con un chequeo de salud que pruebe la conectividad real. SQLite embebido (ADR-001) vive
dentro del proceso: si el contenedor de la API se recrea, los datos se pierden con él, y no se
puede compartir entre varias réplicas.

Al mismo tiempo, el equipo no quiere perder lo que hoy funciona bien: las pruebas corren en
segundos sin infraestructura y el SQL es explícito y revisable. La Arquitectura Hexagonal
(ADR-003) ya aísla la persistencia detrás de `IncidentRepositoryPort`, así que el cambio debe
quedarse en la capa de adaptadores.

Restricciones: sin ORM; SQL parametrizado; mismas reglas de dominio y mismos resultados con
cualquier motor; arranque reproducible con un solo comando.

---

## 2. Opciones Consideradas

1. **Opción A — PostgreSQL con un ORM (SQLAlchemy 2.x + Alembic) para todos los entornos**:
   - *Ventajas*: un solo modelo de persistencia; migraciones versionadas; el ORM abstrae
     diferencias de dialecto y facilita cambiar de motor otra vez.
   - *Desventajas*: las pruebas pasan a necesitar un servidor PostgreSQL (o un dialecto distinto
     del de producción); se agrega una capa que oculta el SQL que el equipo optimiza a mano
     (N+1, índices); más dependencias y más superficie para aprender.
2. **Opción B — Persistencia dual sin ORM: SQLite para desarrollo y pruebas, PostgreSQL con
   `psycopg[binary]` para producción, elegidos por `DATABASE_URL`; ejecución con Docker Compose
   en dos contenedores (`api` + `db` con `postgres:16-alpine`)**:
   - *Ventajas*: las pruebas siguen sin infraestructura; producción usa un servidor dedicado con
     volumen persistente; el SQL sigue explícito; el cambio se limita a un adaptador nuevo y a
     la factory que ya selecciona por URL.
   - *Desventajas*: dos adaptadores que mantener en paridad y dos dialectos de SQL; el esquema
     se duplica en cada adaptador; las diferencias entre motores solo se detectan si también se
     prueba contra PostgreSQL.
3. **Opción C — Seguir con SQLite en un volumen montado en el contenedor**:
   - *Ventajas*: cero dependencias nuevas; un solo adaptador.
   - *Desventajas*: no es una base dedicada: un solo escritor, sin acceso concurrente desde
     varias réplicas y con riesgo de corrupción en volúmenes de red; el chequeo de salud no
     prueba nada que esté fuera del proceso.

---

## 3. Decisión Arquitectónica

Se elige la **Opción B**. Es la única que cumple a la vez la necesidad de Plataforma (servidor
dedicado y conectividad verificable) y la restricción del equipo (pruebas rápidas sin
infraestructura y SQL explícito). La duplicación entre adaptadores se acota así:

- Las fechas se guardan como **TEXT en ISO 8601** en ambos motores, para que el dominio reciba
  exactamente los mismos valores y el orden por fecha sea idéntico.
- Ambos adaptadores implementan el mismo puerto y se eligen solo por el esquema de
  `DATABASE_URL` (`sqlite:///...` o `postgresql://...`; si no hay variable, SQLite en memoria).
- El chequeo de salud ejecuta una consulta real contra el motor configurado.

```mermaid
flowchart LR
    subgraph compose["Docker Compose"]
        subgraph api["Contenedor api (python:3.12-slim + uv)"]
            IN["Adaptadores REST / CLI"] --> SVC["IncidentService"]
            SVC --> PORT["IncidentRepositoryPort"]
            PG_AD["Adaptador PostgreSQL (psycopg)"] -. implementa .-> PORT
        end
        subgraph db["Contenedor db (postgres:16-alpine)"]
            PG[("PostgreSQL + volumen persistente")]
        end
        PG_AD -- "DATABASE_URL" --> PG
    end
    subgraph local["Desarrollo y pruebas (sin contenedores)"]
        SQ_AD["Adaptador SQLite (sqlite3)"]
    end
    SQ_AD -. implementa .-> PORT
```

---

## 4. Consecuencias y Trade-offs

- **Positivas**: datos que sobreviven a la recreación del contenedor de la API; base compartible
  entre réplicas; despliegue reproducible con `docker compose up`; el dominio y los casos de uso
  no cambian; las pruebas siguen corriendo sin Docker.
- **Negativas / Trade-offs**: cada cambio de esquema se escribe dos veces; guardar fechas como
  TEXT renuncia a los tipos y funciones de fecha de PostgreSQL; se agrega `psycopg[binary]` como
  dependencia; la suite rápida no ejercita el dialecto de PostgreSQL, así que hace falta al
  menos una verificación contra el contenedor real. Sin migraciones versionadas, el esquema se
  crea con `CREATE ... IF NOT EXISTS`; si el esquema crece habrá que revisar esa decisión.
