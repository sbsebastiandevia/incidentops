# Feature Specification: Ciclo de vida, duplicados y auditoría de SLA

**Feature Branch**: `003-incident-lifecycle-sla`

**Created**: 2026-11-23

**Status**: Clarified

**Input**: User description: "Necesitamos guardar los incidentes cuando llegan, avisar si ya había otro equivalente abierto, y consultar cómo va su SLA tanto por API como desde nuestra herramienta CLI."

## Clarifications

### Session 2026-11-23

- Q: ¿Qué datos son obligatorios al registrar un incidente y qué pasa si vienen vacíos? → A: Título y texto del reporte son obligatorios; si alguno está vacío o solo tiene espacios se rechaza (422 en la web, código de salida 1 en la terminal).
- Q: ¿Qué datos son opcionales y qué valor toman si no se envían? → A: Identificador (se genera `INC-` más 8 caracteres hexadecimales en mayúscula), fecha de creación (el momento actual) y estado (`OPEN`).
- Q: ¿Cuándo se considera que un incidente nuevo es duplicado de otro? → A: Cuando comparte la clave de duplicados con un incidente en `OPEN`, `IN_PROGRESS` o `ESCALATION_REQUIRED`; los `RESOLVED` y el propio incidente recién creado no cuentan.
- Q: ¿Contra qué instante se audita el SLA y qué errores existen? → A: Contra un instante de referencia ISO 8601 opcional (por defecto, ahora). Identificador inexistente → 404; instante anterior a la creación → 422 (código 1 en la terminal).
- Q: ¿Qué pasa si se registra un identificador que ya existe? → A: Se actualiza el registro existente con los datos nuevos (no es un error); el incidente no se cuenta como duplicado de sí mismo.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Registrar un incidente y saber si está repetido (Priority: P1)

Operaciones recibe un reporte y lo registra. El sistema lo clasifica, lo guarda y avisa si ya hay
otro incidente equivalente sin resolver, para no abrir dos frentes por el mismo problema.

**Why this priority**: sin registro persistente no hay ciclo de vida ni SLA que auditar.

**Independent Test**: registrar incidentes y verificar la respuesta de clasificación y de duplicado.

**Acceptance Scenarios**:

1. **Given** que no hay incidentes registrados, **When** Operaciones registra "Caída de pagos" con el reporte "HTTP 502 Bad Gateway en pasarela de pagos", **Then** el registro se acepta (201) con severidad P0, equipo `Backend-Core`, `is_duplicate=false` y `duplicate_of=[]`.
2. **Given** un incidente de caída de pagos `RESOLVED` (INC-3001) y otro `OPEN` (INC-3002) con la misma clave de duplicados, **When** se registra un tercer reporte de caída de pagos (INC-3003), **Then** el registro se acepta (201) con `is_duplicate=true` y `duplicate_of=["INC-3002"]`, sin incluir el resuelto.

---

### User Story 2 - Auditar el SLA de un incidente (Priority: P1)

Un líder técnico consulta cuánto tiempo de SLA le queda a un incidente en un instante concreto,
para saber si escalar.

**Why this priority**: es la información que decide escalamientos y penalidades contractuales.

**Independent Test**: registrar un incidente con fecha conocida y consultar su SLA en un instante fijo.

**Acceptance Scenarios**:

1. **Given** un incidente P2 registrado el viernes 2026-11-06T17:00:00, **When** se audita su SLA con referencia lunes 2026-11-09T09:00:00, **Then** el resultado es `elapsed_minutes=120`, `allowed_minutes=480`, `remaining_minutes=360`, `is_breached=false` y `requires_escalation=false` (el fin de semana no cuenta).
2. **Given** que no existe el incidente INC-NOEXISTE, **When** se audita su SLA, **Then** la respuesta es 404; **and Given** el incidente P2 del escenario anterior, **When** se audita con referencia 2026-11-06T16:00:00 (antes de su creación), **Then** la respuesta es 422.

---

### User Story 3 - Registrar y auditar desde la terminal (Priority: P2)

Soporte hace lo mismo desde la terminal.

**Why this priority**: soporte trabaja en terminal y debe obtener los mismos resultados.

**Independent Test**: los comandos `create` y `sla` devuelven lo mismo que la web.

**Acceptance Scenarios**:

1. **Given** una base vacía, **When** soporte ejecuta `create --incident-id INC-3100 --title "Dashboard lento" --raw-text "El dashboard de reportes tarda 5 segundos en cargar" --created-at 2026-11-06T17:00:00` y luego `sla --incident-id INC-3100 --reference-time 2026-11-09T09:00:00`, **Then** ambos comandos terminan con código 0, `create` informa P2 sin duplicados y `sla` informa 120 minutos transcurridos y 360 restantes.
2. **Given** la misma base, **When** soporte ejecuta `create` con título vacío o `sla` de un identificador inexistente, **Then** el comando termina con código 1.

### Edge Cases

- Fechas con zona horaria (`...Z` o `-05:00`) mezcladas con fechas sin zona: se normalizan a la hora del negocio antes de comparar; nunca producen error interno.
- Estado inválido al registrar (p. ej. `CLOSED`): rechazo 422 / código 1.
- Incidente registrado ya como `RESOLVED`: se guarda, pero no es candidato a duplicado de otros.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: El sistema MUST registrar incidentes de forma persistente por web y terminal con el mismo resultado.
- **FR-002**: Título y texto del reporte son obligatorios y no pueden estar vacíos ni contener solo espacios.
- **FR-003**: Si no se envía identificador, el sistema MUST generar uno con formato `INC-<HEX8>`; si no se envía fecha, usa el momento actual; si no se envía estado, usa `OPEN`.
- **FR-004**: Al registrar, el sistema MUST clasificar el reporte con el motor de triaje y guardar severidad, componente, equipo recomendado y clave de duplicados.
- **FR-005**: La respuesta de registro MUST incluir la clasificación completa, `is_duplicate` y `duplicate_of` (lista de identificadores).
- **FR-006**: Un duplicado abierto es otro incidente con la misma clave de duplicados en `OPEN`, `IN_PROGRESS` o `ESCALATION_REQUIRED`, distinto del recién registrado.
- **FR-007**: El sistema MUST auditar el SLA de un incidente en un instante de referencia opcional, con minutos transcurridos, permitidos, restantes, incumplimiento y escalamiento.
- **FR-008**: Auditar un incidente inexistente MUST devolver "no encontrado" (404 / código 1); un instante anterior a la creación MUST rechazarse (422 / código 1).

### Key Entities

- **Incidente**: identificador, título, componente, severidad, estado, fecha de creación, fecha de resolución, equipo recomendado y clave de duplicados.
- **Auditoría de SLA**: resultado calculado al vuelo para un instante; no se guarda.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: Los 5 escenarios de aceptación pasan de forma automatizada.
- **SC-002**: Para el caso de referencia (P2 viernes 17:00 → lunes 09:00) el SLA reporta exactamente 120 minutos, igual por web y por terminal.
- **SC-003**: Ningún incidente `RESOLVED` aparece jamás en `duplicate_of`.

## Assumptions

- La clasificación al registrar es la misma del triaje (H001); no se permite elegir la severidad a mano.
- El texto completo del reporte se usa para clasificar; se conserva el título como descripción corta.
- Las fechas sin zona horaria se interpretan como hora local del negocio (Colombia, UTC-5).
