---
name: bdd-acceptance
description: Cómo redactar escenarios BDD Given/When/Then en lenguaje de negocio para spec.md y convertirlos 1:1 en pruebas pytest test_bdd_* con TestClient (FastAPI) y CliRunner (Typer). Usar al ejecutar /speckit.specify o /speckit.clarify, al escribir criterios de aceptación o al crear archivos tests/test_spec_*.py.
---

# Escenarios BDD y pruebas de aceptación

## Redactar escenarios (spec.md)

Estilo Dan North: cada escenario describe un comportamiento que le importa a Operaciones.

```markdown
**Escenario N — <título corto en lenguaje de negocio>**
- **Given** <contexto: qué incidentes existen, en qué estado, qué día y hora>
- **When** <acción de un actor: registrar, consultar, clasificar>
- **Then** <resultado observable: código de respuesta, severidad, minutos, banderas>
```

- Usa el vocabulario del dominio: incidente, severidad, SLA, duplicado abierto, equipo, horario
  hábil.
- No nombres clases Python, tablas SQL, módulos ni librerías.
- Los valores esperados son concretos (`elapsed_minutes=120`, `404`), nunca "debería funcionar".
- Las fechas son explícitas (`2026-11-06T17:00:00`) para que el resultado sea determinista.
- Incluye al menos un caso de error y un escenario de paridad por CLI.

## Convertir escenarios en pruebas

- Archivo: `tests/test_spec_<NNN>_<tema>.py`, una función `test_bdd_<escenario>` por escenario
  (parametriza solo variantes del mismo escenario).
- API: `fastapi.testclient.TestClient(create_app(service))`. CLI:
  `typer.testing.CliRunner().invoke(cli_app, [...])`, revisando `exit_code` y `json.loads(stdout)`.
- Aislamiento: cada prueba usa su propio repositorio SQLite `:memory:` desde los fixtures de
  `tests/conftest.py`. Para la CLI, `DATABASE_URL` apunta a un archivo temporal (`tmp_path`).
- Prepara el Given llamando al servicio o a la API, no insertando SQL a mano.
- Fija `created_at` y `reference_time`; nunca dependas del reloj real.
- Los asserts verifican exactamente los valores del Then.

```bash
uv run pytest -v
```
