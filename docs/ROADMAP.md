# Roadmap — IncidentOps

| Hito | Nombre | Resultado esperado para el negocio |
| :--- | :--- | :--- |
| **H001** | Triaje multi-interfaz | Clasificar y enrutar reportes de forma determinista, sin guardarlos, para consumo inmediato desde la web y desde la terminal. |
| **H002** | Resumen de incidentes activos | Consultar los incidentes activos, cuántos incumplen su SLA y filtrar por componente, desde la web y la terminal. |
| **H003** | Ciclo de vida, duplicados y SLA | Registrar los incidentes entrantes de forma persistente, avisar si ya hay otro equivalente abierto y auditar su SLA en cualquier instante de referencia. |
| **H004** | Persistencia relacional dedicada y runtime en contenedores | Ejecutar el servicio de forma reproducible en contenedores, con una base de datos relacional dedicada y un chequeo real de conectividad. |

Cada hito se especifica en `specs/` antes de implementarse y respeta `docs/constitution.md`.
