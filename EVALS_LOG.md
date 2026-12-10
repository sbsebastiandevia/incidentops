# Bitácora de Evaluación de Agentes (*Graders & Evals*) — Semana 4 (`EVALS_LOG.md`)

**Estudiante(s)**: `Sebastián Morales (Grupo 4, ISIA)`

**Fecha**: `2026-12-09`

**Modelos Utilizados (`GEMINI_MODEL` / `GEMINI_JUDGE_MODEL` / `GEMINI_EMBEDDING_MODEL`)**: `gemini-3.5-flash-lite / gemini-3.5-flash / gemini-embedding-001 (768 dimensiones)`

**Servidor MLflow (`MLFLOW_TRACKING_URI`)**: `http://127.0.0.1:5000`

Cómo lo corrí: Docker sigue sin arrancar en mi equipo (virtualización apagada en la BIOS), así
que no usé los contenedores del perfil `eval`. En su lugar levanté lo mismo como procesos
locales en los mismos puertos: PostgreSQL 16.2 con pgvector 0.6.2 (binarios del paquete
`pgserver`) en `127.0.0.1:5433`, base `incidentops_eval`, y `mlflow server` 3.18.1 con SQLite
en `127.0.0.1:5000`. El código no cambia, solo `EVAL_DATABASE_URL` y `MLFLOW_TRACKING_URI`.
`docker-compose.yml` sí tiene `db-eval` y `mlflow` bajo `profiles: ["eval"]`.

El juez no es `gemini-2.5-flash` como sugiere la guía: mi cuenta lo lista, pero al llamarlo
Google responde que ya no está disponible para usuarios nuevos. Usé `gemini-3.5-flash`, que es
distinto del modelo del agente y más capaz.

Implementé con Kiro como agente de IA. Los pasos de Spec Kit (`specify`, `clarify`, `plan`,
`tasks`, `analyze`) se hicieron con Kiro sobre las plantillas de `.specify/`, no ejecutando los
comandos `/speckit.*` dentro de OpenCode. Yo definí el alcance, decidí cómo correrlo sin Docker,
revisé los resultados e hice la calibración humana de la sección 2.

---

## 1. Comparación Cuantitativa: *Baseline* Determinista vs. Agentes LangGraph (MLflow 3)

### 1.1 Deduplicación (`incidentops-dedup-evals` — 8 casos)

| Corrida en MLflow | `duplicate_decision_exact/mean` | `short_circuit_strategy/mean` | `dedup_rationale_groundedness/mean` | Observaciones Clave por Caso |
| :--- | :---: | :---: | :---: | :--- |
| `dedup_heuristic_baseline` | 0.750 | 0.000 | 0.750 | Acierta los duplicados léxicos (INC-1006, INC-3101) y, de casualidad, INC-1008, porque las reglas le dan la misma clave que INC-1003. Falla INC-3202 (caída de cobros sin "502", la clave no coincide) y cae en la trampa INC-4101: marca el disco lleno de `pg_dump` como duplicado de INC-1005 porque la clave sale de las palabras "PostgreSQL" y "conexiones". El 0.000 de estrategia es esperado: nunca usa el agente. |
| `dedup_langgraph_agent` | 0.875 | 0.750 | 0.875 | Recupera el parafraseado INC-3202 y rechaza las dos trampas (INC-3203 Redis/JWT, INC-4101 `pg_dump`). Falla INC-1008: pgvector trae a INC-1003 como candidato, pero Gemini decide que "planes e historial" no es el mismo dashboard. Los únicos INC-4102 e INC-4103 no cortocircuitan: con `gemini-embedding-001` incidentes sin relación igual superan la similitud 0,50, así que se llamó al LLM (que respondió bien "no duplicado"). Gasta llamadas de más; el umbral está bajo para este modelo de embeddings. |

En una corrida anterior (`--skip-judge`) Gemini devolvió dos 503 por alta demanda y el agente cayó
a `heuristic_fallback`; `short_circuit_strategy` lo marcó en "no" aunque la decisión final fuera
correcta. Ese es justo el caso que la exactitud sola no muestra.

### 1.2 Triaje (`incidentops-triage-evals` — 10 casos)

| Corrida en MLflow | `severity_exact_match/mean` | `team_exact_match/mean` | `domain_contract_and_strategy/mean` | `triage_rationale_quality/mean` | Observaciones Clave por Caso |
| :--- | :---: | :---: | :---: | :---: | :--- |
| `triage_rules_baseline` | 0.700 | 0.900 | 0.000 | 0.714 (7 de 10 calificados) | Acierta los 7 casos de la Semana 1. Falla los tres que no traen palabras clave: TRIAGE-08 (checkout caído) y TRIAGE-09 (cobro en carrito) quedan P3 en vez de P0, y TRIAGE-10 (Ingress de Kubernetes) queda P3/Backend-Core en vez de P1/Platform-SRE. Su justificación en esos casos es "Sin regla coincidente: requiere revisión humana". El 0.000 de contrato es esperado: la métrica mide si respondió el agente. En 3 casos el juez no alcanzó a responder (cuota). |
| `triage_langgraph_agent` | 1.000 | 1.000 | 0.900 | 0.900 | Acierta severidad y equipo en los 10, incluidos TRIAGE-08, 09 y 10. En TRIAGE-09 pgvector trajo a INC-1001 entre los similares y el agente lo menciona. El 0.900 de contrato es TRIAGE-06 (INC-1007): Gemini devolvió 503 y respondió el respaldo por reglas (`heuristic_fallback`). Acertó igual, pero `domain_contract_and_strategy` dejó ver la degradación. El juez dijo "no" solo en TRIAGE-04. |

Sobre el juez de esta tabla: con `gemini-3.5-flash` se acabó la cuota gratuita diaria (20
llamadas) a mitad de la corrida del agente. Volví a calificar esas 10 trazas con
`python -m evals.rejudge_run --judge-model gemini-3.5-flash-lite`, que guarda el veredicto en las
mismas trazas sin repetir el agente. El 0.900 del agente lo puso entonces el mismo modelo que
escribió las justificaciones: hay riesgo de sesgo de auto-preferencia, y es una razón más para la
auditoría humana de abajo. El 0.714 del baseline sí es de `gemini-3.5-flash`.

---

## 2. Auditoría de Calibración Humano-vs-Juez (`triage_rationale_quality` sobre `triage_langgraph_agent`)

| Caso | Severidad / Equipo Obtenidos | Veredicto Humano (`yes`/`no`) | Veredicto Juez LLM (`yes`/`no`) | ¿Acuerdo? | Comentario Crítico / Motivo de Desacuerdo |
| :--- | :--- | :---: | :---: | :---: | :--- |
| `TRIAGE-01` | P0 / Backend-Core | yes | yes | Sí | Cita la caída total de cobros que dice el reporte. |
| `TRIAGE-02` | P2 / Security-IAM | yes | yes | Sí | Explica que es una sola cuenta y no se deja llevar por "hoy mismo". |
| `TRIAGE-03` | P2 / Backend-Core | yes | yes | Sí | Lentitud sin errores, bien ligada a P2. |
| `TRIAGE-04` | P3 / Backend-Core | yes | no | No | El juez castigó el equipo: dice que Backend-Core no cuadra con `frontend-ui`. Pero en IncidentOps no existe equipo de frontend, y las reglas del dominio mandan los cambios de UI a Backend-Core. El juez no conoce esa regla. |
| `TRIAGE-05` | P1 / Data-DBA | yes | yes | Sí | Usa las cifras reales (94 %, timeouts). |
| `TRIAGE-06` | P0 / Security-IAM | yes | yes | Sí | Es el texto del respaldo por reglas (hubo 503). Es corto, pero correcto y apoyado en el reporte. |
| `TRIAGE-07` | P3 / Platform-SRE | yes | yes | Sí | Tarea programable en staging. |
| `TRIAGE-08` | P0 / Backend-Core | yes | yes | Sí | Nadie puede comprar y la facturación está caída, como dice el reporte. |
| `TRIAGE-09` | P0 / Backend-Core | no | yes | No | Afirma "caída total de la capacidad de cobro", pero el reporte solo dice que "sigue fallando el cobro en el carrito" para clientes retail. El "total" lo infiere el agente. El juez lo dejó pasar. |
| `TRIAGE-10` | P1 / Platform-SRE | yes | yes | Sí | Usa el 35 % y explica degradación grave, no caída. |

### Matriz de Confusión 2×2 y Análisis del Juez
- **TP** (Humano=`yes`, Juez=`yes`): `8` | **TN** (Humano=`no`, Juez=`no`): `0`
- **FP del juez** (Humano=`no`, Juez=`yes`): `1` (TRIAGE-09) | **FN del juez** (Humano=`yes`, Juez=`no`): `1` (TRIAGE-04)
- **Acuerdo simple (`(TP + TN) / 10`)**: `80%` *(Kappa de Cohen: $p_o = 0.80$; $p_e = 0.9 \cdot 0.9 + 0.1 \cdot 0.1 = 0.82$; $\kappa = (0.80 - 0.82) / (1 - 0.82) \approx -0.11$)*
- **Lectura**: el 80 % parece bueno, pero el kappa sale cerca de 0. Como casi todo es "yes" (9 de 10 para ambos), acertar por azar ya daba 82 %. El juez no demostró que distinga una buena justificación de una mala: sus dos errores son justo los dos casos difíciles. Con 10 casos y un solo "no" humano esto es poca evidencia, pero alcanza para no confiar ciegamente en el 0.900.
- **Propuesta de mejora concreta a la rúbrica del juez**:
  1. Darle el contexto del dominio en las instrucciones: "los equipos válidos son Backend-Core, Platform-SRE, Data-DBA y Security-IAM; los cambios de interfaz los atiende Backend-Core porque no hay equipo de frontend". Así evita el falso negativo de TRIAGE-04.
  2. Pedirle que verifique cada afirmación de impacto contra el texto: "si el rationale dice 'total', 'todos' o 'nadie' y el reporte no lo dice, responde no". Así habría atrapado TRIAGE-09.
  3. Agregar al golden más justificaciones malas a propósito (por ejemplo, versiones con datos inventados), para que la matriz tenga casos TN y el kappa signifique algo.

---

## 3. Análisis Arquitectónico y Metodológico

1. **Elección de Plataforma (`ADR-006`)**: elegimos MLflow 3 autohospedado porque era la única
   opción que cumplía todo a la vez: un solo contenedor liviano, Apache 2.0 sin partes pagas, sin
   cuentas externas y con `make_judge` que habla directo con Gemini (`gemini:/<modelo>`).
   LangSmith es lo más natural para LangGraph, pero su plan gratis solo existe en la nube y
   autohospedarlo es Enterprise pago con Kubernetes. Arize Phoenix también es un contenedor
   liviano, pero tiene licencia Elastic 2.0 y hay que armarlo con varios paquetes. Langfuse es
   MIT y tiene muy buena UI, pero levanta 6 o 7 contenedores (con ClickHouse, Redis y MinIO), y
   eso en mi portátil no es viable. Para proteger el núcleo, `mlflow` está en el `banned-api` de
   los `ruff.toml` de `src/domain/`, `src/application/` y `src/adapters/inbound/`. Si alguien
   importa `mlflow` ahí, `ruff check` falla con `TID251`. Además hay una prueba que revisa que
   ningún archivo de `src/` mencione `mlflow`. Todo lo de evaluación queda en `evals/`.
2. **Sesgos del *LLM-as-a-Judge***: si el juez es el mismo modelo que generó la justificación,
   tiende a calificarla con más indulgencia, porque "piensa" igual (sesgo de auto-preferencia).
   Por eso el agente usa `gemini-3.5-flash-lite` y el juez `gemini-3.5-flash`. Son modelos
   distintos, aunque de la misma familia, así que el sesgo se reduce pero no desaparece.
   `generate_rationale_first=True` obliga al juez a escribir su razonamiento antes del
   "yes"/"no". Eso ayuda contra el sesgo de verbosidad (premiar textos largos aunque sean
   vagos), porque tiene que señalar qué parte del texto cumple cada criterio. En la rúbrica
   también puse explícito "no premies la longitud". El acuerdo simple engaña cuando casi todo es
   "yes": si 9 de 10 casos son buenos, un juez que siempre dice "yes" saca 90 % sin evaluar
   nada. Por eso hay que mirar la matriz 2×2 y el kappa, que descuentan el acuerdo por azar.
3. **Orden Causal (`ADR-006` $\rightarrow$ Constitución $\rightarrow$ Spec Kit `006`)**:
   - Primero el ADR-006 fijó la plataforma y la frontera (`evals/` fuera de `src/`, perfil
     `eval`). Luego la Constitución subió a 2.1.0 (MINOR) con el principio VII, que lo vuelve
     regla para cualquier evaluación futura.
   - `/speckit.clarify` aclaró cinco cosas:
     - qué `strategy` se espera (`langgraph_agent`) y que el parámetro real es `strategy` y no
       `strategy_name` como dice la guía;
     - que `predict_fn` recibe solo `incident_id` y `raw_text`;
     - cómo se evita que el agente se encuentre a sí mismo en pgvector (excluye su propio ID);
     - que el juez no ve `expectations`, para no mezclar exactitud con calidad de la
       justificación;
     - qué modelo usa el juez.
   - `/speckit.analyze` encontró que SC-002 (corrida en vivo) y SC-003 (calibración humana) no
     tenían tarea, y se agregaron T017 y T018. También señaló que el baseline siempre saca 0 en
     `domain_contract_and_strategy`, porque esa métrica mide si respondió el agente. No es un
     error, pero hay que leerlo así.
   - Sin estos pasos habría implementado con `strategy_name=...` (que no existe) y con un juez
     que veía la respuesta correcta.

---

## 4. Evidencia de Verificación

### 4.1 Análisis Estático (`uv run ruff check src/ evals/ tests/`) y Suite *Offline* (`uv run pytest -v`)
```text
$ uv run ruff check src/ evals/ tests/
All checks passed!

$ uv run pytest -v
(108 pruebas recogidas: las heredadas de las Semanas 2 y 3 más tests/test_week4_dedup_evals.py
 y tests/test_week4_triage_evals.py)
...
tests/test_week4_triage_evals.py::test_bdd_golden_de_triaje_tiene_10_casos_y_cubre_severidades_y_equipos PASSED
tests/test_week4_triage_evals.py::test_bdd_scorers_exactos_dan_yes_y_no[scorer0-severity] PASSED
tests/test_week4_triage_evals.py::test_bdd_scorers_exactos_dan_yes_y_no[scorer1-recommended_team] PASSED
tests/test_week4_triage_evals.py::test_bdd_contrato_y_estrategia_detecta_literales_invalidos_y_degradacion[...] PASSED (5 variantes)
tests/test_week4_triage_evals.py::test_bdd_juez_de_triaje_se_construye_offline_con_gemini_judge_model PASSED
tests/test_week4_triage_evals.py::test_bdd_runner_arma_dos_corridas_nombradas_sobre_el_corpus_de_db_eval PASSED
tests/test_week4_triage_evals.py::test_mlflow_prohibido_por_ruff_en_el_nucleo[src/domain] PASSED
tests/test_week4_triage_evals.py::test_mlflow_prohibido_por_ruff_en_el_nucleo[src/application] PASSED
tests/test_week4_triage_evals.py::test_mlflow_prohibido_por_ruff_en_el_nucleo[src/adapters/inbound] PASSED
tests/test_week4_triage_evals.py::test_ningun_archivo_de_src_importa_mlflow PASSED
================= 106 passed, 2 skipped, 1 warning in 12.42s ==================
```

Las 2 omitidas son las integraciones contra PostgreSQL y pgvector reales de las Semanas 2 y 3
(`TEST_POSTGRES_URL`, `TEST_PGVECTOR_URL`). El warning es una deprecación interna de SQLAlchemy
dentro de MLflow.

### 4.2 Salidas de Consola de las Corridas en MLflow (`run_dedup_eval` y `run_triage_eval`)
```text
$ uv run --env-file .env python -m evals.seed_corpus
Base de evaluación: incidentops_eval (localhost:5433)
Incidentes indexados en db-eval (8):
  - INC-1001
  - INC-1002
  - INC-1003
  - INC-1004
  - INC-1005
  - INC-1007
  - INC-1009
  - INC-1010

$ uv run --env-file .env python -m evals.run_dedup_eval
db-eval sembrada con 8 incidentes; MLflow en http://127.0.0.1:5000
[dedup_heuristic_baseline] run_id=35327dbf1609403f9befbf613fcd63ac
[dedup_langgraph_agent] run_id=55f5d041cc6a43eb92dbd54923e0c525

$ uv run --env-file .env python -m evals.backfill_metrics --experiment incidentops-dedup-evals
dedup_langgraph_agent 55f5d041cc6a43eb92dbd54923e0c525 {'dedup_rationale_groundedness/mean': 0.875, 'duplicate_decision_exact/mean': 0.875, 'short_circuit_strategy/mean': 0.75}
dedup_heuristic_baseline 35327dbf1609403f9befbf613fcd63ac {'dedup_rationale_groundedness/mean': 0.75, 'duplicate_decision_exact/mean': 0.75, 'short_circuit_strategy/mean': 0.0}

$ uv run --env-file .env python -m evals.run_triage_eval          (corrida del baseline)
$ MLFLOW_GENAI_EVAL_MAX_WORKERS=10 uv run --env-file .env python -m evals.run_triage_eval --only triage_langgraph_agent
db-eval sembrada con 8 incidentes; MLflow en http://127.0.0.1:5000
[triage_langgraph_agent] run_id=a637688471b2451a8992b8bbf86e3e0a
corrida                | severity_exact_match/mean | team_exact_match/mean | domain_contract_and_strategy/mean | triage_rationale_quality/mean
-----------------------+---------------------------+-----------------------+-----------------------------------+------------------------------
triage_langgraph_agent | 1.000                     | 1.000                 | 0.900                             | -

$ uv run --env-file .env python -m evals.rejudge_run --experiment incidentops-triage-evals --run-name triage_langgraph_agent --judge-model gemini-3.5-flash-lite
INC-1001 yes | INC-1002 yes | INC-1003 yes | INC-1004 no | INC-1005 yes
INC-1007 yes | INC-1010 yes | INC-4201 yes | INC-T302 yes | INC-T305 yes
{'severity_exact_match/mean': 1.0, 'team_exact_match/mean': 1.0, 'domain_contract_and_strategy/mean': 0.9, 'triage_rationale_quality/mean': 0.9}

triage_rules_baseline 4b8ed1bf97154ed0b850212fa0d6ed18 {'domain_contract_and_strategy/mean': 0.0, 'severity_exact_match/mean': 0.7, 'team_exact_match/mean': 0.9, 'triage_rationale_quality/mean': 0.714}
```

En `http://127.0.0.1:5000` se ven los experimentos `incidentops-dedup-evals` e
`incidentops-triage-evals`, cada uno con sus dos corridas, las métricas `*/mean` y una traza
`predict_fn` por caso con los Feedback de cada scorer y del juez. El detalle caso por caso está en
`evals/dedup_report.md` y `evals/triage_report.md`, generados con `evals.inspect_eval` (no se suben
a Git). En `incidentops-triage-evals` queda además una corrida `triage_langgraph_agent` en estado
RUNNING: es la primera, que detuve cuando se quedó esperando al juez sin cuota.
