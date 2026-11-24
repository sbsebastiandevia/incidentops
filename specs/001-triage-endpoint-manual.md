# Spec 001 — Triaje multi-interfaz (HTTP + CLI)

- **Hito**: H001 (`docs/ROADMAP.md`)
- **Estado**: Aprobada
- **Fecha**: 2026-11-23
- **Modalidad**: SDD manual (sin Spec Kit)

## Requerimiento original

> "Necesitamos exponer el motor de triaje como servicio HTTP para que el frontend lo consuma y
> también como comando CLI para que soporte pueda probar reportes rápido desde terminal."

## Decisiones acordadas en la elicitación

| Pregunta | Decisión |
| :--- | :--- |
| ¿Se guarda el reporte? | No. La operación es stateless; no toca la base de datos. |
| ¿Quién clasifica? | Un único caso de uso compartido: `IncidentService.triage_incident`. |
| Contrato HTTP | `POST /api/v1/incidents/triage` con `{"incident_id": str, "raw_text": str}`. Responde `200 OK` con todos los campos de `TriageResult`. |
| Entradas vacías | Si `incident_id` o `raw_text` están vacíos o solo tienen espacios (`.strip()`), `422 Unprocessable Entity`. |
| Contrato CLI | `triage --incident-id ... --raw-text ...` imprime el mismo resultado en JSON por stdout (código 0); con entradas vacías muestra el error y sale con código 1. |
| Clave de duplicados de la caída de pagos | `payments-gateway:http-502-outage` (antes `payments-gateway:http-502`). INC-1001 e INC-1006 deben seguir compartiéndola. |

## Escenarios de aceptación

**Escenario 1 — Caída crítica de la pasarela de pagos**
- **Given** un reporte "HTTP 502 Bad Gateway en pasarela de pagos"
- **When** se solicita su triaje por HTTP
- **Then** la respuesta es `200` con severidad `P0`, componente `payments-gateway`, equipo
  `Backend-Core` y clave de duplicados `payments-gateway:http-502-outage`.

**Escenario 2 — Cuenta bloqueada con urgencia subjetiva**
- **Given** un usuario que reporta que su cuenta quedó bloqueada y necesita entrar "hoy"
- **When** se solicita su triaje por HTTP
- **Then** la respuesta es `200` con severidad `P2` y equipo `Security-IAM`, sin subir a `P0`
  por la palabra "hoy".

**Escenario 3 — Entradas vacías**
- **Given** un reporte con `raw_text="   "` o con `incident_id=""`
- **When** se solicita su triaje por HTTP
- **Then** la respuesta es `422 Unprocessable Entity`.

**Escenario 4 — Paridad en la terminal**
- **Given** el reporte de la caída de pagos
- **When** soporte ejecuta `triage --incident-id INC-1001 --raw-text "HTTP 502 Bad Gateway en pasarela de pagos"`
- **Then** obtiene un JSON válido con severidad `P0` y equipo `Backend-Core`, y el comando
  termina con código 0.

## Fuera de alcance

Persistir el reporte, detectar duplicados contra incidentes existentes y calcular SLA (hitos
H002 y H003).
