# Feature Specification: Persistencia relacional dedicada y runtime en contenedores

**Feature Branch**: `004-postgres-container-runtime`

**Created**: 2026-11-23

**Status**: Clarified

**Input**: User description: "Necesitamos preparar el servicio para ejecutarse en contenedores junto con una base de datos relacional dedicada en producción y exponer un chequeo real de salud de conectividad."

**Decisión de arquitectura**: `docs/adr/004-persistencia-postgresql-y-runtime-contenedores.md` (Constitución v1.1.0, principio IV).

## Clarifications

### Session 2026-11-23

- Q: ¿Qué debe comprobar el chequeo de salud y qué responde? → A: Una consulta real a la base configurada. Si responde: éxito con `{"status": "ok", "database": "connected"}`; si no: servicio no disponible (503) con `{"status": "error", "database": "unavailable"}`. Mismo chequeo con el comando de terminal `health` (código 0 / 1).
- Q: ¿Cómo se elige la base de datos sin cambiar código? → A: Con la variable `DATABASE_URL`: `postgresql://...` usa la base relacional dedicada; `sqlite:///...` o la variable ausente (por defecto en memoria) usan la base embebida para desarrollo y pruebas.
- Q: ¿Cuántos contenedores y quién arranca primero? → A: Dos, `api` y `db`. La API solo arranca cuando la base informa que está lista, y la propia API declara su salud usando el chequeo de salud.
- Q: ¿Los datos deben sobrevivir a recrear los contenedores? → A: Sí, la base usa un volumen persistente con nombre.
- Q: ¿Las pruebas automatizadas requieren Docker? → A: No. La suite completa corre sin contenedores; la verificación contra la base dedicada es una prueba adicional que se activa solo si hay una base disponible.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Chequeo de salud con conectividad real (Priority: P1)

Plataforma y el orquestador de contenedores necesitan saber si el servicio puede atender
pedidos de verdad, no solo si el proceso está vivo.

**Why this priority**: sin un chequeo real, el orquestador enruta tráfico a una API que no llega
a su base de datos.

**Independent Test**: consultar el chequeo con la base disponible y con la base caída.

**Acceptance Scenarios**:

1. **Given** una base de datos configurada y disponible, **When** Plataforma consulta `GET /health` o ejecuta el comando `health`, **Then** recibe 200 (código 0 en terminal) con `{"status": "ok", "database": "connected"}`.
2. **Given** que la base de datos no responde (el chequeo de persistencia informa falla), **When** Plataforma consulta `GET /health`, **Then** recibe 503 con `{"status": "error", "database": "unavailable"}`.

---

### User Story 2 - Elegir la base de datos por configuración (Priority: P1)

El mismo artefacto se usa en el portátil del desarrollador y en producción; solo cambia la
configuración.

**Why this priority**: desarrollo y pruebas deben seguir siendo rápidos y sin infraestructura.

**Independent Test**: crear el servicio con distintas `DATABASE_URL` y verificar qué base usa.

**Acceptance Scenarios**:

1. **Given** `DATABASE_URL=postgresql://usuario:clave@db:5432/incidentops`, **When** arranca el servicio, **Then** usa la base relacional dedicada; **and Given** `DATABASE_URL=sqlite:///./local.db` o la variable ausente, **When** arranca, **Then** usa la base embebida (en memoria si no hay variable). En ambos casos el almacenamiento cumple el mismo contrato de persistencia.

---

### User Story 3 - Levantar el servicio completo con un comando (Priority: P2)

Plataforma quiere levantar API y base con un solo comando, de forma reproducible.

**Why this priority**: es el paso previo a desplegar en cualquier entorno con contenedores.

**Independent Test**: validar la definición de contenedores y, si hay motor de contenedores, levantarla y consultar el chequeo de salud.

**Acceptance Scenarios**:

1. **Given** el repositorio clonado, **When** Plataforma ejecuta `docker compose up --build`, **Then** se levantan dos contenedores: `db` (PostgreSQL 16 Alpine con volumen persistente y chequeo `pg_isready`) y `api` (Python 3.12 slim con `uv`, `DATABASE_URL` apuntando a `db`, arranque condicionado a que `db` esté sana y chequeo propio sobre `/health`), y `http://localhost:8000/health` responde `{"status": "ok", "database": "connected"}`.

### Edge Cases

- `DATABASE_URL` con un esquema no soportado (p. ej. `mysql://`): el servicio no arranca y el mensaje indica los esquemas válidos.
- La base dedicada se cae después de arrancar: `/health` pasa a 503 sin que el proceso muera; al volver la base, vuelve a 200.
- La base dedicada todavía no existe al construir el servicio: crear el servicio no debe fallar; el esquema se crea en el primer uso.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: El sistema MUST exponer un chequeo de salud por web (`GET /health`) y por terminal (`health`) que ejecute una consulta real contra la base configurada.
- **FR-002**: Con la base disponible, el chequeo MUST responder éxito con `status=ok` y `database=connected`; si no, 503 (código 1) con `status=error` y `database=unavailable`.
- **FR-003**: El sistema MUST elegir la base por `DATABASE_URL`: `postgresql://` o `postgres://` → base dedicada; `sqlite:///` o ausente → base embebida (`:memory:` por defecto).
- **FR-004**: Los dos almacenamientos MUST cumplir el mismo contrato de persistencia y producir los mismos resultados para registro, duplicados, resumen y SLA.
- **FR-005**: El repositorio MUST incluir la definición de imagen, un archivo de exclusiones para la imagen y la definición de los dos contenedores descrita en la Historia 3.

### Non-Functional Requirements

- **NFR-001 (Reproducibilidad)**: la imagen se construye con dependencias bloqueadas (`uv.lock`) y sin dependencias de desarrollo.
- **NFR-002 (Disponibilidad)**: la API no arranca antes de que la base esté lista; el orquestador puede detectar una API sin base usando su chequeo de salud.
- **NFR-003 (Persistencia)**: los datos sobreviven a `docker compose down` y `up` (volumen con nombre); solo `down -v` los borra.
- **NFR-004 (Seguridad)**: credenciales por variables de entorno con valores de desarrollo sobreescribibles; ningún secreto en el código fuente; SQL siempre parametrizado; la imagen corre con un usuario sin privilegios.
- **NFR-005 (Velocidad de pruebas)**: la suite completa corre sin Docker en menos de 10 segundos.
- **NFR-006 (Tamaño)**: la imagen excluye `.git`, entornos virtuales, cachés, bases locales y especificaciones.

### Key Entities

- **Estado de salud**: estado general (`ok`/`error`) y estado de la base (`connected`/`unavailable`).
- **Configuración de base de datos**: URL que determina el motor y el destino.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: Los 4 escenarios de aceptación pasan de forma automatizada (el de contenedores, como validación de la definición y, con motor disponible, levantándolos).
- **SC-002**: Con los contenedores arriba, `/health` responde `ok` en menos de 1 segundo.
- **SC-003**: Las pruebas de hitos anteriores (001-003) siguen pasando sin cambios en sus expectativas.

## Assumptions

- La migración de datos existentes de SQLite a PostgreSQL está fuera de alcance (no hay datos productivos todavía).
- Las credenciales del `docker-compose.yml` son de desarrollo; en producción se inyectan desde el entorno.
- Un solo nodo de base de datos; réplicas y respaldos quedan para hitos posteriores.
