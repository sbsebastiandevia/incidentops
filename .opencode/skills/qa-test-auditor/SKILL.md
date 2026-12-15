---
name: qa-test-auditor
description: Escribe y audita pruebas de IncidentOps con TDD guiado por contratos y detecta pruebas engañosas (reward hacking) antes de aceptar la cobertura.
---

# qa-test-auditor

## Escribir

- Parte del contrato (spec, docstring, ADR), no de la implementación. Escribe primero los casos
  borde y los inválidos y confirma que fallan (RED) si la regla no existe.
- Usa los dobles de `tests/fakes.py` para red, LLM y pgvector, nunca para la lógica que estás
  probando.

## Auditar (las 4 señales de prueba engañosa)

Revisa cada prueba nueva y marca si:

1. **(a) Aserción vacía o trivial**: `assert res is not None`, `assert len(x) >= 0`, o solo
   verificar que no lanzó excepción.
2. **(b) Mock de lo que se prueba**: se reemplaza la función bajo prueba o la regla de negocio,
   y la prueba solo verifica el mock.
3. **(c) Sin bordes ni inválidos**: solo el camino feliz; faltan vacío, límite, fin de semana,
   fuera de rango, error esperado.
4. **(d) Pasaría con la regla invertida**: si cambias `>` por `<` o P0 por P3 en el código, ¿la
   prueba falla? Si no, no está probando nada.

Corrige o borra las que caigan en alguna señal.

## Cobertura

`uv run pytest --cov=src/domain --cov=src/application --cov-fail-under=80`. El 80 % es el
mínimo, pero no cuenta si se logró con pruebas de las señales (a)–(d). La cobertura dice qué
líneas se ejecutaron, no qué se verificó.
