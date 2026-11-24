# Feature Specification: Resumen de incidentes activos

**Feature Branch**: `002-active-incidents-summary`

**Created**: 2026-11-23

**Status**: Clarified

**Input**: User description: "Necesitamos consultar el resumen de incidentes actualmente activos (OPEN e IN_PROGRESS) tanto por API HTTP como por CLI, indicando el total activo, cuántos incumplieron su SLA y el detalle de cada incidente (título, componente, severidad, estado, minutos transcurridos y si requiere escalamiento), permitiendo filtrar opcionalmente por componente."

## Clarifications

### Session 2026-11-23

- Q: ¿Por qué interfaces se consulta el resumen y con qué parámetros? → A: Consulta web de resumen de incidentes con filtro opcional por componente, y comando de terminal `summary` con `--component` y `--reference-time` opcionales.
- Q: ¿Qué se responde si no hay incidentes activos o ninguno coincide con el componente? → A: Respuesta exitosa con total activo 0, incumplidos 0 y lista vacía (no es un error).
- Q: ¿Contra qué instante se miden los minutos transcurridos? → A: Contra un instante de referencia opcional; si no se indica, contra el momento actual.
- Q: ¿Qué estados cuentan como activos en este resumen? → A: Solo `OPEN` e `IN_PROGRESS`; `RESOLVED` nunca aparece.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Ver el resumen global de incidentes activos (Priority: P1)

El equipo de Operaciones abre el dashboard y necesita saber cuántos incidentes siguen en curso,
cuántos ya incumplieron su SLA y el detalle de cada uno.

**Why this priority**: es la vista que usa el turno de guardia para decidir qué atender primero.

**Independent Test**: con incidentes abiertos, en progreso y resueltos registrados, la consulta
devuelve solo los activos con sus totales.

**Acceptance Scenarios**:

1. **Given** dos incidentes activos (uno `OPEN` P0 de pagos creado el lunes 2026-11-09 a las 08:00 y uno `IN_PROGRESS` P2 de reportes creado el lunes a las 09:00) y uno `RESOLVED`, **When** Operaciones consulta el resumen con referencia lunes 2026-11-09 10:00, **Then** el total activo es 2, hay 1 incumplido (el P0 lleva 120 min de 60 permitidos) y el resuelto no aparece.

---

### User Story 2 - Filtrar el resumen por componente (Priority: P2)

Un líder técnico quiere ver solo los incidentes activos de su componente.

**Why this priority**: reduce ruido cuando varios equipos comparten el dashboard.

**Independent Test**: con incidentes activos en varios componentes, el filtro devuelve solo los
del componente pedido.

**Acceptance Scenarios**:

1. **Given** el mismo conjunto del escenario anterior, **When** se consulta el resumen filtrando por `reporting-api`, **Then** el total activo es 1, no hay incumplidos y el único incidente es el P2 con 60 minutos transcurridos.

---

### User Story 3 - Resumen vacío (Priority: P2)

Si no hay nada activo, el dashboard debe mostrar ceros en lugar de un error.

**Why this priority**: una respuesta de error confunde al turno y dispara alertas falsas.

**Independent Test**: sin incidentes registrados, la consulta responde correctamente con ceros.

**Acceptance Scenarios**:

1. **Given** que no hay incidentes activos para `frontend-ui`, **When** se consulta el resumen filtrando por ese componente, **Then** la respuesta es exitosa con total activo 0, incumplidos 0 y lista vacía.

---

### User Story 4 - Consultar el resumen desde la terminal (Priority: P3)

Soporte necesita el mismo resumen desde la terminal.

**Why this priority**: soporte trabaja en terminal; debe ver los mismos números que el dashboard.

**Independent Test**: el comando de terminal devuelve el mismo resumen que la consulta web.

**Acceptance Scenarios**:

1. **Given** los incidentes del escenario 1, **When** soporte ejecuta `summary --reference-time 2026-11-09T10:00:00`, **Then** obtiene un JSON con total activo 2 e incumplidos 1, y el comando termina con código 0.

### Edge Cases

- Instante de referencia con formato inválido en la terminal: mensaje de error y código de salida 1.
- Componente inexistente: se trata como resumen vacío (escenario 3).
- Un P2/P3 creado fuera del horario hábil acumula 0 minutos hasta la siguiente ventana hábil.
- Instante de referencia anterior a la creación de algún incidente activo: rechazo 422 / código 1
  (comportamiento agregado durante el hito 003; registrado aquí al revisar la trazabilidad).

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: El sistema MUST ofrecer un resumen de incidentes activos por web y por terminal con el mismo resultado.
- **FR-002**: Solo los estados `OPEN` e `IN_PROGRESS` cuentan como activos.
- **FR-003**: El resumen MUST incluir el total activo, la cantidad que incumplió su SLA y, por cada incidente: identificador, título, componente, severidad, estado, minutos transcurridos, si incumplió y si requiere escalamiento.
- **FR-004**: El usuario MAY filtrar por un componente; sin filtro se devuelven todos los activos.
- **FR-005**: El usuario MAY indicar un instante de referencia; por defecto se usa el momento actual.
- **FR-006**: Los minutos y banderas de SLA MUST seguir las reglas de la Constitución (24/7 para P0-P1, horario hábil para P2-P3, escalamiento al 75 %).
- **FR-007**: Sin coincidencias, la respuesta MUST ser exitosa con ceros y lista vacía.

### Key Entities

- **Incidente activo**: incidente en `OPEN` o `IN_PROGRESS` con su evaluación de SLA al instante de referencia.
- **Resumen**: total activo, total incumplido y lista de incidentes activos.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: Los 4 escenarios de aceptación pasan de forma automatizada.
- **SC-002**: La web y la terminal devuelven los mismos totales para los mismos datos e instante.
- **SC-003**: Con 10 000 incidentes registrados, el resumen filtrado por componente responde en menos de la mitad del tiempo que el repositorio heredado de la Semana 1 (34 ms por consulta medido en este equipo).

## Assumptions

- Los incidentes ya existen en el almacenamiento; registrarlos es parte del hito H003.
- No hay paginación: los volúmenes esperados por componente son de cientos de incidentes.
- El instante de referencia es hora local del negocio, igual que las fechas de creación.
