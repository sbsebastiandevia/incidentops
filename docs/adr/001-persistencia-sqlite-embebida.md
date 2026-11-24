# ADR-001: Persistencia embebida con `sqlite3` de la librería estándar

- **Estado**: Aceptado
- **Fecha**: 2026-11-23
- **Autor(es)**: Sebastián Morales (Grupo 4, ISIA)
- **Reemplaza a**: —

> Nota: esta decisión ya estaba vigente desde la Semana 1 (el repositorio heredado usa `sqlite3`
> sin otras dependencias de base de datos), pero no tenía un ADR propio. Se registra ahora porque
> la Constitución y los ADRs posteriores necesitan citarla.

---

## 1. Contexto y Problema

IncidentOps guarda incidentes y políticas de SLA. En esta etapa el sistema corre en una sola
máquina, los volúmenes son pequeños (decenas de miles de filas en los benchmarks) y lo prioritario
es que cualquier integrante del curso pueda clonar el repositorio y ejecutarlo sin instalar
servicios adicionales. Hay que elegir dónde y cómo se persisten los datos.

Restricciones: cero servicios externos para desarrollar y probar, SQL parametrizado (sin
concatenar entradas del usuario) y pruebas rápidas y aisladas.

---

## 2. Opciones Consideradas

1. **Opción A — SQLite embebido con `sqlite3` de la librería estándar**:
   - *Ventajas*: no agrega dependencias ni procesos; base `:memory:` ideal para pruebas aisladas;
     SQL estándar suficiente para joins e índices.
   - *Desventajas*: un solo escritor a la vez; no sirve como base compartida entre varias
     instancias del servicio.
2. **Opción B — Servidor relacional dedicado (PostgreSQL) accedido con un ORM (SQLAlchemy)**:
   - *Ventajas*: concurrencia real, listo para producción y despliegues con varias réplicas.
   - *Desventajas*: obliga a levantar un servidor para desarrollar y probar, suma dependencias y
     una capa de abstracción que esconde el SQL que el curso quiere analizar (N+1, índices).

---

## 3. Decisión Arquitectónica

Se elige la **Opción A**. Para el alcance actual el costo operativo de un servidor dedicado no se
justifica, y trabajar con SQL explícito permite diagnosticar y optimizar consultas. Queda como
restricción: **solo `sqlite3` de la librería estándar, sin dependencias externas de base de datos
ni ORMs**. Cambiar de motor requiere un ADR nuevo.

---

## 4. Consecuencias y Trade-offs

- **Positivas**: entorno reproducible con `uv sync`, pruebas sin infraestructura, control total
  del SQL.
- **Negativas / Trade-offs**: sin concurrencia de escritura ni despliegue multi-instancia; cuando
  el servicio se ejecute en contenedores con datos compartidos habrá que revisar esta decisión.
