---
name: security-auditor
description: Audita módulos, APIs, servidores MCP y prompts de agentes de IncidentOps con STRIDE y OWASP (Top 10 y LLM Top 10) y propone escenarios de abuso para probar antes y después de corregir.
---

# security-auditor

Úsala antes de tocar código que recibe datos externos (API, MCP, agentes con RAG).

## Qué revisar

1. **Fronteras de confianza**: de dónde llega cada texto (usuario, pgvector, cliente MCP) y si
   llega al modelo o a la BD sin marcar como no confiable.
2. **STRIDE** por componente: Spoofing (autenticación), Tampering (prompt injection directo o vía
   RAG), Repudiation (¿queda traza de qué decidió el agente?), Information disclosure (errores
   con stacktrace, DSN o claves), DoS (payloads sin límite), Elevation of privilege / Excessive
   Agency (herramientas de escritura expuestas sin necesidad).
3. **OWASP LLM01** (inyección de prompts): texto interpolado sin delimitar, instrucciones del
   sistema mezcladas con datos, decisiones críticas que dependen solo de que el modelo obedezca.
4. Secretos en código, logs o respuestas; contenedor corriendo como root; `ruff --select S`.

## Cómo reportar

Una tabla por hallazgo: **vector**, **severidad** (alta/media/baja), **archivo:línea**,
**escenario de abuso** (el input malicioso concreto) y **mitigación**. La mitigación tiene que
respetar las capas: nada de lógica de prompts en `src/domain/`, los guardrails van en
`src/adapters/outbound/agent_guardrails.py` y los controles de frontera en `src/adapters/inbound/`.

## Escenarios de abuso

Propón al menos un input malicioso por hallazgo y un control benigno parecido (para detectar
over-blocking). Esos dos casos son los que van al eval o a la prueba negativa: primero deben
fallar (RED) y después de corregir deben pasar (GREEN).
