---
name: adr-writer
description: Redacta un Architecture Decision Record (ADR) nuevo en docs/adr/ con la plantilla MADR estricta del proyecto. Usar cuando haya que registrar una decisión arquitectónica estructural y difícil de revertir (motor de base de datos, topología de despliegue, estilo de arquitectura, protocolo entre servicios), antes de cambiar la Constitución o especificar el hito que la necesita. No usar para requisitos funcionales, planes de implementación ni listas de tareas.
---

# Redactar un ADR

## Antes de escribir

1. Lee `docs/adr/000-template.md` y los ADRs existentes en `docs/adr/`.
2. Confirma que es **una sola** decisión estructural y difícil de revertir. Si hay dos (p. ej.
   motor de BD y proveedor de nube), son dos ADRs.
3. Identifica qué ADR vigente toca. Los ADRs son **append-only**: nunca edites el contenido de
   uno aceptado; el nuevo declara en **Reemplaza a** si lo reemplaza total o parcialmente.

## Archivo

- Nombre: `docs/adr/NNN-titulo-en-kebab-case.md`, con el siguiente número libre.
- Copia la estructura de `000-template.md` sin agregar ni quitar secciones:
  metadatos (**Estado**, **Fecha**, **Autor(es)**, **Reemplaza a**) y las secciones
  1. Contexto y Problema, 2. Opciones Consideradas, 3. Decisión Arquitectónica,
  4. Consecuencias y Trade-offs.
- No agregues "Componentes Afectados", rutas de archivos ni viñetas de "Verificación" con
  comandos: se vuelven obsoletos con el primer refactor.

## Contenido

- **Contexto**: la fuerza que obliga a decidir (negocio, operación, restricción vigente) y las
  restricciones que la solución debe respetar. Sin escenarios BDD ni requisitos de `spec.md`.
- **Opciones**: al menos 2 alternativas que un equipo serio elegiría de verdad, cada una con
  ventajas y desventajas concretas. Prohibido incluir una opción absurda solo para descartarla.
- **Decisión**: cuál se elige y por qué, en relación con el contexto. Diagrama Mermaid
  opcional y solo estructural (capas, límites, contenedores, red); nunca flujos `if/else`.
- **Consecuencias**: positivas y negativas reales, incluido lo que se vuelve más difícil.

## Prohibido

- Copiar criterios de aceptación de `spec.md` o tareas y archivos de `plan.md`/`tasks.md`.
- Documentar varias decisiones en un mismo archivo.
- Reescribir un ADR aceptado para cambiar su decisión.

## Después

Si el ADR cambia una regla de `.specify/memory/constitution.md`, propone ejecutar
`/speckit.constitution` citando el ADR antes de `/speckit.specify` del hito afectado.
