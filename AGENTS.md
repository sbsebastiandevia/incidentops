# AGENTS.md — IncidentOps

Guía operativa para agentes de código que trabajen en este repositorio. Describe cómo está
organizado el proyecto hoy y cómo ejecutarlo. Las reglas de arquitectura y de dominio viven en
`docs/constitution.md`; las decisiones históricas, en `docs/adr/`.

## Stack

- Python >= 3.10 (fijado en 3.12 con `.python-version`), gestionado con `uv`.
- Única dependencia: `tiktoken` (auditoría de tokens de la Semana 1).
- Persistencia: SQLite de la librería estándar (`sqlite3`), en memoria.

## Estructura

```
src/
  models.py              Entidades: Incident, SLARule, SLAEvaluation, TriageResult
  triage_rules.py        Motor de triaje por tabla de reglas ordenadas
  sla_calculator.py      SLA 24/7 (P0-P1) y horario hábil L-V 08:00-18:00 (P2-P3)
  incident_repository.py Repositorio SQLite (consulta N+1 intencional, sin refactorizar)
  context_audit.py       Auditoría de tokens (Semana 1, no modificar)
data/sample_incidents.json  10 incidentes de ejemplo (INC-1001..INC-1010)
docs/adr/                   ADRs (plantilla en 000-template.md)
```

## Comandos

Siempre desde la raíz del repositorio:

```bash
uv sync
uv run python -m src.triage_rules                         # 10 incidentes, debe dar 10/10
uv run python -m src.sla_calculator                       # 9 casos borde, debe dar 9/9
uv run python -m src.incident_repository --records 10000  # benchmark del repositorio
```

Los módulos de verificación terminan con código distinto de 0 si algún caso falla.

## Reglas de trabajo

- Trabajar primero en modo **Plan** (leer, preguntar, proponer) y pasar a **Build** solo con el
  plan aprobado.
- No agregar dependencias sin una especificación que las justifique.
- No cambiar severidades, reglas de SLA ni claves de duplicados sin actualizar los casos
  esperados (`EXPECTED` en `triage_rules.py`, `_run_demo` en `sla_calculator.py`).
- Toda decisión estructural nueva se registra como ADR en `docs/adr/` antes de implementarla.
