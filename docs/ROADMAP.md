# Roadmap — IncidentOps

| Hito | Nombre | Resultado esperado para el negocio |
| :--- | :--- | :--- |
| **H001** | Triaje multi-interfaz | Clasificar y enrutar reportes de forma determinista, sin guardarlos, para consumo inmediato desde la web y desde la terminal. |
| **H002** | Resumen de incidentes activos | Consultar los incidentes activos, cuántos incumplen su SLA y filtrar por componente, desde la web y la terminal. |
| **H003** | Ciclo de vida, duplicados y SLA | Registrar los incidentes entrantes de forma persistente, avisar si ya hay otro equivalente abierto y auditar su SLA en cualquier instante de referencia. |
| **H004** | Persistencia relacional dedicada y runtime en contenedores | Ejecutar el servicio de forma reproducible en contenedores, con una base de datos relacional dedicada y un chequeo real de conectividad. |
| **H005** | Triaje agéntico con respaldo determinista | Sustituir las reglas literales de severidad, componente, equipo y clave de correlación por un agente que use incidentes similares como referencia, conservando el motor determinista como respaldo automático en REST, CLI y MCP. |
| **H006** | Evaluación sistemática de agentes (*Graders & Evals*) | Tener una suite reproducible que compare con números los clasificadores deterministas heredados contra los agentes LangGraph, tanto en métricas exactas como en calidad de la justificación (*LLM-as-a-Judge*), sobre una plataforma de evaluación autohospedada en contenedores. |

Cada hito se especifica en `specs/` antes de implementarse y respeta `docs/constitution.md`.
