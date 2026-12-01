# Feature Specification: Triaje agéntico con respaldo determinista

**Feature Branch**: `005-langgraph-triage-agent`

**Created**: 2026-12-01

**Status**: Clarified

**Input**: User description: "Cuando llegue un reporte de incidente (ya sea para triaje directo o para registro completo), queremos que el sistema entienda el problema real incluso si no usa palabras clave literales, consulte incidentes pasados parecidos como referencia de contexto y nunca deje de responder aunque falle el servicio de IA."

**Decisión de arquitectura**: `docs/adr/005-agente-triaje-langgraph-con-fallback.md` (Constitución v2.0.0, principios I y VI).

## Clarifications

### Session 2026-12-01

- Q: ¿Cómo sabe quien consulta si la clasificación la hizo el agente o las reglas? → A: Toda respuesta de triaje incluye `strategy`: `"langgraph_agent"` si clasificó el agente, `"heuristic_fallback"` si se usaron las reglas porque el agente no pudo, y `"heuristic"` en el modo heredado sin clasificador inyectado. En el registro el campo se llama `triage_strategy`, para no confundirlo con la estrategia de duplicados.
- Q: ¿Qué incidentes históricos se usan como referencia y cuántos se devuelven? → A: Se buscan en todo el historial registrado, abiertos y resueltos, con similitud mínima 0.45 y un máximo de 3. Sus identificadores se devuelven en `similar_incident_ids` (lista; vacía si no hay o si la búsqueda falla). Son contexto, no duplicados.
- Q: ¿Qué pasa si la búsqueda de similares falla o no encuentra nada? → A: El agente clasifica igual con el texto del reporte; nunca aborta por la búsqueda.
- Q: ¿Cuándo se usan las reglas en lugar del agente? → A: Si falta `GEMINI_API_KEY`, si el modelo devuelve error o se agota el tiempo, o si la respuesta trae una severidad o un equipo fuera de los valores válidos. En todos esos casos la respuesta es válida y trae `strategy="heuristic_fallback"`.
- Q: ¿Siguen valiendo las validaciones de entrada y los contratos anteriores? → A: Sí. `incident_id` o `raw_text` vacíos (o el `title` al registrar) se rechazan antes de llamar al agente o a la base: 422 en la web, código 1 en la terminal y error controlado en MCP. Los campos nuevos se agregan sin quitar ni renombrar los existentes, y las pruebas de las Semanas 2 y 3 siguen pasando sin cambiar sus expectativas.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Entender reportes que no usan palabras clave (Priority: P1)

Operaciones recibe reportes escritos por clientes con sus propias palabras. El sistema debe
reconocer una caída total de cobros aunque nadie mencione "502" ni "urgente".

**Why this priority**: una caída de pagos clasificada como P3 no despierta a nadie.

**Independent Test**: enviar un reporte parafraseado y comprobar severidad, componente, equipo y estrategia.

**Acceptance Scenarios**:

1. **Given** el agente de triaje disponible, **When** Operaciones solicita el triaje de "Los usuarios no logran finalizar compras con tarjeta en el checkout de la tienda web; toda la facturación está caída desde hace 15 minutos", **Then** la clasificación es `P0`, componente `payments-gateway`, equipo `Backend-Core` y `strategy="langgraph_agent"`.

---

### User Story 2 - Apoyarse en incidentes parecidos del historial (Priority: P1)

Antes de clasificar, el agente revisa incidentes pasados parecidos para mantener el mismo
componente, equipo y clave de correlación que ya usó el equipo.

**Why this priority**: la consistencia con el historial permite agrupar reportes del mismo problema.

**Independent Test**: con incidentes similares registrados, un reporte nuevo devuelve sus identificadores como referencia.

**Acceptance Scenarios**:

1. **Given** dos incidentes de caída de cobros registrados (INC-5001 abierto e INC-5002 resuelto), **When** se solicita el triaje de "Sigue fallando el cobro en carrito para clientes retail, mismo síntoma en checkout", **Then** `similar_incident_ids` contiene INC-5001 e INC-5002 (como máximo 3 IDs), la clasificación usa el mismo componente que esos incidentes (`payments-gateway`) y la clave conocida del catálogo para ese síntoma (`payments-gateway:http-502-outage`), y `strategy="langgraph_agent"`.

---

### User Story 3 - Seguir respondiendo aunque falle la IA (Priority: P1)

Si el servicio de IA no está disponible, el triaje debe seguir funcionando con las reglas.

**Why this priority**: el triaje es crítico; un proveedor gratuito puede quedarse sin cuota.

**Independent Test**: provocar error del modelo, ausencia de clave o respuesta inválida y verificar una respuesta válida.

**Acceptance Scenarios**:

1. **Given** que el modelo de IA falla, no hay `GEMINI_API_KEY` o el modelo responde una severidad inexistente, **When** se solicita el triaje de "HTTP 502 Bad Gateway en pasarela de pagos", **Then** la respuesta es exitosa con la clasificación de las reglas (`P0`, `Backend-Core`) y `strategy="heuristic_fallback"`.

---

### User Story 4 - Rechazar entradas vacías antes de consultar la IA (Priority: P2)

**Why this priority**: no se gasta cuota ni se guarda basura con entradas vacías.

**Independent Test**: enviar entradas en blanco y verificar el rechazo sin llamadas al agente.

**Acceptance Scenarios**:

1. **Given** el agente disponible, **When** se solicita triaje o registro con `raw_text="   "`, `incident_id=""` o `title=" "`, **Then** la solicitud se rechaza (422 / código 1 / error controlado en MCP) y el agente y el almacenamiento no reciben ninguna llamada.

---

### User Story 5 - El mismo resultado en web, terminal y asistentes de IA (Priority: P2)

**Why this priority**: soporte, frontend y asistentes deben ver la misma clasificación.

**Independent Test**: el mismo reporte por REST, CLI y MCP produce la misma clasificación y los mismos campos nuevos.

**Acceptance Scenarios**:

1. **Given** el mismo servicio con el agente disponible, **When** se clasifica el reporte parafraseado por la web (`POST /api/v1/incidents/triage`), por la terminal (`triage`) y por MCP (`triage_incident`), y se registra por MCP (`create_incident`), **Then** las cuatro respuestas traen la misma severidad y equipo, `strategy` (o `triage_strategy` en el registro) igual a `"langgraph_agent"` y el campo `similar_incident_ids`.

### Edge Cases

- El agente propone un componente nuevo que no está en el catálogo: se acepta si tiene formato `kebab-case`; la clave se arma como `<componente>:<síntoma>`.
- La búsqueda de similares devuelve el mismo incidente que se está registrando (upsert): se excluye por identificador.
- El modelo tarda más del tiempo límite: se trata como error y se usa el respaldo.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: El triaje directo y el registro MUST usar el mismo clasificador inyectado.
- **FR-002**: Antes de clasificar, el agente MUST consultar incidentes similares del historial (abiertos y resueltos, mínimo 0.45, máximo 3).
- **FR-003**: Si la búsqueda falla o no encuentra nada, el agente MUST clasificar igual.
- **FR-004**: Si falta la clave, el modelo falla o la respuesta es inválida, el sistema MUST usar las reglas y responder `strategy="heuristic_fallback"`.
- **FR-005**: Las respuestas de triaje MUST incluir `strategy` y `similar_incident_ids`; las de registro, `triage_strategy` y `similar_incident_ids`.
- **FR-006**: Las entradas vacías MUST rechazarse antes de invocar al agente o al almacenamiento.
- **FR-007**: Los contratos y pruebas existentes MUST seguir funcionando sin cambios en sus expectativas.

### Key Entities

- **Resultado de triaje**: severidad, componente, equipo, clave de correlación, justificación, estrategia e incidentes similares de referencia.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: Los 5 escenarios pasan de forma automatizada y sin red.
- **SC-002**: En la prueba en vivo, los Casos 2 y 4 del taller (parafraseado y fuga entre empresas), que las reglas dejan en P3, quedan en P0 o P1.
- **SC-003**: Sin clave de IA, el 100 % de las solicitudes de triaje responde con un resultado válido.

## Assumptions

- El agente usa Gemini en el plan gratuito; la cuota puede agotarse durante la prueba en vivo.
- El catálogo de componentes, equipos y claves conocidas sale de la tabla de reglas del dominio.
- No se agregan playbooks ni runbooks externos: el único contexto adicional es el historial de incidentes.
