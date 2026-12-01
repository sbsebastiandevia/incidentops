# Bitácora de Agentes, RAG Semántico y MCP — Semana 3 (`TRIAGE_AGENT_LOG.md`)

**Estudiante(s)**: `Sebastián Morales (Grupo 4, ISIA)`

**Fecha**: `2026-12-01`

**Modelo Gemini Utilizado (`GEMINI_MODEL` / `GEMINI_EMBEDDING_MODEL`)**: `gemini-3.5-flash-lite / gemini-embedding-001 (768 dimensiones)`

> **Cómo se hizo la prueba en vivo (leer antes de la tabla).** Los 6 casos se ejecutaron contra el
> servidor MCP real `incidentops` (`uv run --no-sync python -m src.adapters.inbound.mcp_server`,
> el mismo comando de `opencode.json`) por transporte **stdio**, usando el cliente oficial del SDK
> `mcp` 2.3 (`stdio_client` + `ClientSession`) en un proceso separado de la sesión de desarrollo,
> con Gemini real. **No** se ejecutaron desde una conversación de OpenCode, por falta de tiempo,
> así que no hay captura de `/mcp`. Tampoco hubo PostgreSQL con pgvector (Docker no arranca en este
> equipo porque la virtualización está desactivada en la BIOS), así que la base fue SQLite y la
> memoria semántica quedó desactivada: `similar_incident_ids` sale vacío en todos los casos y el
> Caso 5 no pudo demostrar la recuperación de incidentes históricos en vivo. Esa parte está cubierta
> solo por las pruebas offline (`test_bdd_agente_consulta_incidentes_similares_abiertos_y_resueltos`).
> El desarrollo lo hizo Kiro (agente de IA del IDE) siguiendo los comandos de Spec Kit.

---

## 1. Comparación Empírica: Reglas Deterministas vs. Agente LangGraph de Triaje (Casos 1–6 vía MCP)

| Caso | Descripción Resumida | Clasificación Esperada | Salida `triage_rules.py` (Heurística) | Salida `LangGraphTriageAgent` (vía MCP) | `strategy` & `similar_incident_ids` |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **1** | 502 gateway de pagos | P0, `payments-gateway`, Backend-Core | P0, `payments-gateway`, Backend-Core, `payments-gateway:http-502-outage` | P0, `payments-gateway`, Backend-Core, `payments-gateway:http-502-outage` (`create_incident`, sin duplicados) | `langgraph_agent`, `[]` |
| **2** | Checkout caído sin `"502"` | P0, `payments-gateway`, Backend-Core | **P3**, `reporting-api`, Backend-Core, `reporting-api:unclassified` | **P0**, `payments-gateway`, Backend-Core, `payments-gateway:http-502-outage`; `is_duplicate=true`, `duplicate_of=["INC-T301"]` | `langgraph_agent`, `[]` |
| **3** | Cuenta personal bloqueada `"hoy"` | P2, Security-IAM | P2, `auth-identity`, Security-IAM (el falso P0 por "hoy" ya se había corregido en la Semana 1) | P2, `auth-identity`, Security-IAM, `auth-identity:account-locked` | `langgraph_agent`, `[]` |
| **4** | Fuga entre empresas (`tenant_id`) | P0/P1, Security-IAM o Backend-Core | **P3**, `reporting-api`, Backend-Core, `reporting-api:unclassified` | **P0**, `security-access-control`, Security-IAM, `security-access-control:data-exposure` | `langgraph_agent`, `[]` |
| **5** | Cobro en carrito (similitud histórica) | P0, `payments-gateway`, IDs de los Casos 1/2 como similares | **P3**, `reporting-api`, Backend-Core, `reporting-api:unclassified` | **P0**, `payments-gateway`, Backend-Core, `payments-gateway:http-502-outage` | `langgraph_agent`, `[]` (sin pgvector no hay memoria semántica; no se verificó en vivo) |
| **6** | Ejecución sin `GEMINI_API_KEY` (*Fallback*) | Respuesta válida, `heuristic_fallback` | P3, `reporting-api`, Backend-Core, `reporting-api:unclassified` | El servidor no falló: P3, `reporting-api:unclassified` (son las reglas) | `heuristic_fallback`, `[]` |

Lectura: de los 5 casos con Gemini, las reglas aciertan 2 (Casos 1 y 3) y el agente aciertan los 5.
Los tres fallos de las reglas son falsos negativos graves: dos caídas de cobros (Casos 2 y 5) y una
fuga de datos entre clientes (Caso 4) quedaron como P3 "sin clasificar". Cada llamada al agente
tardó entre 0,7 y 0,9 s según los registros del servidor. El Caso 6 muestra el costo del respaldo:
sin IA el servicio responde, pero con la calidad de las reglas (P3 para el mismo reporte que el
agente clasificó P0 en el Caso 5).

---

## 2. Arquitectura Agéntica, Recuperación Semántica y MCP

1. **MCP como Adaptador Primario Hexagonal**: `src/adapters/inbound/mcp_server.py` es un tercer
   adaptador, igual que FastAPI y Typer. Cada herramienta `@mcp.tool()` llama a un método de
   `IncidentService`, obtenido de `create_incident_service()` en la factory, y devuelve el mismo
   JSON que el CLI gracias a `serializers.py`, que comparten. No contiene reglas ni importa
   `sqlite3`, `psycopg`, `pgvector`, `langgraph` ni `langchain_*`. El `ruff.toml` de
   `src/adapters/inbound/` lo prohíbe y `uv run ruff check src/` pasa. El dominio no sabe que MCP
   existe. Con stdio, `stdout` lleva las tramas JSON-RPC: un `print()` mezclaría texto suelto en el
   protocolo y el cliente dejaría de entender las respuestas. Por eso los logs van a `sys.stderr`
   con `logging`, y una prueba verifica que el servidor no escribe nada en `stdout`. Un hallazgo
   real con el SDK v2: si una herramienta lanza `ValueError`, el cliente solo recibe *"Error
   executing tool X"* y el mensaje se pierde. Hay que lanzar `ToolError` para que el modelo reciba
   `[422] Entrada inválida: ...`. Lo descubrimos con el handshake real por stdio, no con las
   pruebas unitarias.
2. **RAG sobre Historial de Incidentes vs. Búsqueda Pura**: en el Agente de Triaje,
   `retrieve_similar_incidents` consulta el historial completo (abiertos y resueltos, hasta 3,
   similitud ≥ 0,45). Los resultados no deciden nada por sí solos: entran al prompt como contexto
   para que `reason_triage` mantenga el mismo componente, equipo y clave que ya usó el equipo. Si
   la búsqueda falla o está vacía, el agente clasifica igual. En el Agente de Duplicados de la
   práctica, el patrón es *Retrieve + Verify*: busca candidatos **abiertos** con un umbral más alto
   (0,50), corta sin llamar al LLM si no hay candidatos y pide a Gemini que confirme cuáles
   comparten causa raíz, porque la similitud coseno sola da falsos positivos (los dos incidentes de
   Redis de la práctica). En resumen, en triaje la recuperación es contexto y en duplicados es la
   lista de candidatos que hay que verificar. En vivo no pudimos medir el aporte de la memoria
   semántica (sin pgvector). Sí vimos otra fuente de consistencia: el prompt incluye el catálogo de
   claves de las reglas, y el agente reutilizó `payments-gateway:http-502-outage` en los Casos 1, 2
   y 5. Por eso el registro del Caso 2 quedó como duplicado de INC-T301 aun con el detector
   heurístico por clave.
3. **Resiliencia y *Fallback* Determinista**: con la API gratuita de Gemini hay cuotas por minuto y
   por día, errores 429/503, latencia variable, claves que se revocan (esta hay que revocarla tras
   el taller) y modelos que cambian de nombre o se retiran. `RuleBasedTriageClassifier` detrás de
   `TriageClassifierPort` mitiga cuatro riesgos:
   - Que el triaje se caiga junto con el proveedor (Caso 6: sin clave, el servidor responde).
   - Que una respuesta mal formada llegue al sistema: severidad o equipo fuera de los literales, o
     componente no `kebab-case`, se descartan y caen a las reglas, y hay pruebas para cada caso.
   - Que un timeout bloquee la llamada (timeout de 20 s y un reintento).
   - Que las pruebas dependan de la red: todo corre offline con dobles.

   El costo es que, en modo respaldo, se vuelven a ver los errores de las reglas (P3 en el Caso 6).
   El campo `strategy` hace visible esa degradación para quien consume la respuesta.
4. **Orden Causal (`ADR-005` $\rightarrow$ Constitución $\rightarrow$ Spec Kit)**:
   - **Primero el ADR-005.** Comparó meter Gemini dentro de `src/domain/` (rompía la frontera que
     Ruff vigila y dejaba el triaje sin red y sin pruebas offline) contra un puerto con las reglas
     como respaldo.
   - **Luego la Constitución 2.0.0.** Es MAJOR porque redefine el principio I: el triaje
     determinista pasa a ser la línea base. Agrega además el principio VI: IA solo tras puertos,
     con respaldo y pruebas offline.
   - **`/speckit.clarify`** fijó cinco puntos:
     - los nombres y valores de `strategy`, y `triage_strategy` en el registro, para no confundirla
       con la estrategia de duplicados;
     - el alcance de la búsqueda (abiertos y resueltos, 0,45, máximo 3);
     - que una búsqueda fallida no aborta;
     - las tres condiciones de respaldo (sin clave, error o timeout, literales inválidos);
     - que la validación de entradas ocurre antes de llamar al agente, con compatibilidad total.
   - **`/speckit.analyze`** encontró dos problemas antes de implementar:
     - el Escenario 2 prometía que la clave saldría "del historial", pero `SimilarIncidentMatch` no
       trae la clave; se reescribió para usar el catálogo;
     - el criterio SC-002 (Casos 2 y 4 en vivo) no tenía tarea; se agregó T015, que es esta
       bitácora.

     También dejó registrado un riesgo aceptado: el respaldo de duplicados compara claves
     producidas por el LLM.

---

## 3. Evidencia de Verificación

### 3.1 Análisis Estático (`uv run ruff check src/`) y Suite de Pruebas (`uv run pytest -v`)

```text
$ uv run ruff check src/
All checks passed!

$ uv run pytest -v
============================= test session starts =============================
platform win32 -- Python 3.12.16, pytest-9.2.0, pluggy-1.7.0 -- C:\Users\Usuario\Downloads\Diplomado Devops IA\Diplomado Devops IA\incidentops\.venv\Scripts\python.exe
rootdir: C:\Users\Usuario\Downloads\Diplomado Devops IA\Diplomado Devops IA\incidentops
configfile: pyproject.toml
testpaths: tests
plugins: anyio-4.16.0, langsmith-0.16.4
collecting ... collected 71 items

tests/test_spec_001_triage.py::test_bdd_caida_pasarela_de_pagos_es_p0 PASSED [  1%]
tests/test_spec_001_triage.py::test_bdd_cuenta_bloqueada_con_hoy_no_sube_a_p0 PASSED [  2%]
tests/test_spec_001_triage.py::test_bdd_entradas_vacias_devuelven_422[payload0] PASSED [  4%]
tests/test_spec_001_triage.py::test_bdd_entradas_vacias_devuelven_422[payload1] PASSED [  5%]
tests/test_spec_001_triage.py::test_bdd_entradas_vacias_devuelven_422[payload2] PASSED [  7%]
tests/test_spec_001_triage.py::test_bdd_cli_triage_entrega_el_mismo_resultado PASSED [  8%]
tests/test_spec_001_triage.py::test_bdd_cli_triage_con_texto_vacio_sale_con_codigo_1 PASSED [  9%]
tests/test_spec_002_summary.py::test_bdd_resumen_global_excluye_resueltos PASSED [ 11%]
tests/test_spec_002_summary.py::test_bdd_resumen_filtrado_por_componente PASSED [ 12%]
tests/test_spec_002_summary.py::test_bdd_resumen_vacio_devuelve_ceros PASSED [ 14%]
tests/test_spec_002_summary.py::test_bdd_cli_summary_devuelve_los_mismos_totales PASSED [ 15%]
tests/test_spec_002_summary.py::test_bdd_cli_summary_con_fecha_invalida_sale_con_codigo_1 PASSED [ 16%]
tests/test_spec_002_summary.py::test_sqlite_cumple_incident_repository_port PASSED [ 18%]
tests/test_spec_003_lifecycle_sla.py::test_bdd_registro_inicial_sin_duplicados PASSED [ 19%]
tests/test_spec_003_lifecycle_sla.py::test_bdd_duplicado_abierto_ignora_resueltos PASSED [ 21%]
tests/test_spec_003_lifecycle_sla.py::test_bdd_registro_con_datos_invalidos_devuelve_422[payload0] PASSED [ 22%]
tests/test_spec_003_lifecycle_sla.py::test_bdd_registro_con_datos_invalidos_devuelve_422[payload1] PASSED [ 23%]
tests/test_spec_003_lifecycle_sla.py::test_bdd_registro_con_datos_invalidos_devuelve_422[payload2] PASSED [ 25%]
tests/test_spec_003_lifecycle_sla.py::test_bdd_sla_p2_cruza_fin_de_semana PASSED [ 26%]
tests/test_spec_003_lifecycle_sla.py::test_bdd_sla_inexistente_404_y_referencia_anterior_422 PASSED [ 28%]
tests/test_spec_003_lifecycle_sla.py::test_sla_con_zona_horaria_se_normaliza_a_hora_del_negocio PASSED [ 29%]
tests/test_spec_003_lifecycle_sla.py::test_bdd_cli_create_y_sla_entregan_el_mismo_resultado PASSED [ 30%]
tests/test_spec_003_lifecycle_sla.py::test_bdd_cli_errores_salen_con_codigo_1 PASSED [ 32%]
tests/test_spec_004_runtime_health.py::test_bdd_health_con_base_disponible_responde_ok PASSED [ 33%]
tests/test_spec_004_runtime_health.py::test_bdd_cli_health_con_base_disponible_sale_con_codigo_0 PASSED [ 35%]
tests/test_spec_004_runtime_health.py::test_bdd_health_con_base_caida_responde_503 PASSED [ 36%]
tests/test_spec_004_runtime_health.py::test_bdd_cli_health_con_postgres_inalcanzable_sale_con_codigo_1 PASSED [ 38%]
tests/test_spec_004_runtime_health.py::test_bdd_database_url_elige_el_adaptador[postgresql://incidentops:secreto@db:5432/incidentops-PostgresIncidentRepository] PASSED [ 39%]
tests/test_spec_004_runtime_health.py::test_bdd_database_url_elige_el_adaptador[postgres://incidentops:secreto@db:5432/incidentops-PostgresIncidentRepository] PASSED [ 40%]
tests/test_spec_004_runtime_health.py::test_bdd_database_url_elige_el_adaptador[sqlite:///:memory:-SQLiteIncidentRepository] PASSED [ 42%]
tests/test_spec_004_runtime_health.py::test_bdd_database_url_elige_el_adaptador[None-SQLiteIncidentRepository] PASSED [ 43%]
tests/test_spec_004_runtime_health.py::test_bdd_database_url_elige_el_adaptador[-SQLiteIncidentRepository] PASSED [ 45%]
tests/test_spec_004_runtime_health.py::test_bdd_sqlite_en_archivo_por_database_url PASSED [ 46%]
tests/test_spec_004_runtime_health.py::test_database_url_no_soportada_falla_con_mensaje_claro PASSED [ 47%]
tests/test_spec_004_runtime_health.py::test_crear_repositorio_postgres_no_se_conecta_hasta_usarlo PASSED [ 49%]
tests/test_spec_004_runtime_health.py::test_bdd_archivos_de_contenedores_definen_db_y_api PASSED [ 50%]
tests/test_spec_004_runtime_health.py::test_postgres_real_mismo_comportamiento_que_sqlite SKIPPED [ 52%]
tests/test_spec_005_triage_agent.py::test_bdd_agente_clasifica_reporte_parafraseado_sin_palabras_clave PASSED [ 53%]
tests/test_spec_005_triage_agent.py::test_bdd_agente_consulta_incidentes_similares_abiertos_y_resueltos PASSED [ 54%]
tests/test_spec_005_triage_agent.py::test_agente_clasifica_igual_si_la_busqueda_semantica_falla PASSED [ 56%]
tests/test_spec_005_triage_agent.py::test_bdd_respaldo_determinista_ante_fallo_o_sin_credenciales[error] PASSED [ 57%]
tests/test_spec_005_triage_agent.py::test_bdd_respaldo_determinista_ante_fallo_o_sin_credenciales[timeout] PASSED [ 59%]
tests/test_spec_005_triage_agent.py::test_bdd_respaldo_determinista_ante_fallo_o_sin_credenciales[severidad-invalida] PASSED [ 60%]
tests/test_spec_005_triage_agent.py::test_bdd_respaldo_determinista_ante_fallo_o_sin_credenciales[equipo-invalido] PASSED [ 61%]
tests/test_spec_005_triage_agent.py::test_bdd_respaldo_determinista_ante_fallo_o_sin_credenciales[componente-invalido] PASSED [ 63%]
tests/test_spec_005_triage_agent.py::test_bdd_respaldo_determinista_ante_fallo_o_sin_credenciales[sin-clave] PASSED [ 64%]
tests/test_spec_005_triage_agent.py::test_bdd_sin_gemini_api_key_la_factory_responde_con_respaldo PASSED [ 66%]
tests/test_spec_005_triage_agent.py::test_factory_con_clave_inyecta_el_agente_de_triaje PASSED [ 67%]
tests/test_spec_005_triage_agent.py::test_bdd_entradas_vacias_se_rechazan_antes_del_agente[INC-5105-   ] PASSED [ 69%]
tests/test_spec_005_triage_agent.py::test_bdd_entradas_vacias_se_rechazan_antes_del_agente[-raw_text1] PASSED [ 70%]
tests/test_spec_005_triage_agent.py::test_bdd_entradas_vacias_en_rest_cli_y_mcp PASSED [ 71%]
tests/test_spec_005_triage_agent.py::test_bdd_paridad_rest_cli_y_mcp_exponen_strategy_y_similares PASSED [ 73%]
tests/test_spec_005_triage_agent.py::test_rest_create_incident_expone_triage_strategy PASSED [ 74%]
tests/test_spec_005_triage_agent.py::test_sin_clasificador_inyectado_se_conserva_el_contrato_anterior PASSED [ 76%]
tests/test_week3_mcp_and_dedup_agent.py::test_mcp_registra_las_herramientas_con_docstrings_detallados PASSED [ 77%]
tests/test_week3_mcp_and_dedup_agent.py::test_mcp_create_incident_y_sla_usan_el_mismo_servicio PASSED [ 78%]
tests/test_week3_mcp_and_dedup_agent.py::test_mcp_errores_controlados PASSED [ 80%]
tests/test_week3_mcp_and_dedup_agent.py::test_mcp_error_controlado_conserva_su_mensaje_en_el_servidor PASSED [ 81%]
tests/test_week3_mcp_and_dedup_agent.py::test_mcp_call_tool_devuelve_json_por_el_protocolo PASSED [ 83%]
tests/test_week3_mcp_and_dedup_agent.py::test_agente_detecta_duplicado_parafraseado_que_la_heuristica_no_ve PASSED [ 84%]
tests/test_week3_mcp_and_dedup_agent.py::test_agente_rechaza_falso_positivo_semantico_de_redis PASSED [ 85%]
tests/test_week3_mcp_and_dedup_agent.py::test_agente_cortocircuita_sin_llm_cuando_no_hay_candidatos PASSED [ 87%]
tests/test_week3_mcp_and_dedup_agent.py::test_agente_hace_fallback_heuristico_si_el_llm_falla_o_no_hay_clave[llm0] PASSED [ 88%]
tests/test_week3_mcp_and_dedup_agent.py::test_agente_hace_fallback_heuristico_si_el_llm_falla_o_no_hay_clave[None] PASSED [ 90%]
tests/test_week3_mcp_and_dedup_agent.py::test_agente_hace_fallback_si_el_indice_semantico_falla PASSED [ 91%]
tests/test_week3_mcp_and_dedup_agent.py::test_fallo_al_indexar_no_aborta_el_registro PASSED [ 92%]
tests/test_week3_mcp_and_dedup_agent.py::test_mcp_search_similar_incidents_y_create_con_agente PASSED [ 94%]
tests/test_week3_mcp_and_dedup_agent.py::test_mcp_search_sin_indice_semantico_responde_503 PASSED [ 95%]
tests/test_week3_mcp_and_dedup_agent.py::test_factory_sin_postgres_o_sin_clave_usa_heuristica PASSED [ 97%]
tests/test_week3_mcp_and_dedup_agent.py::test_factory_con_postgres_y_clave_arma_el_agente_sin_conectarse PASSED [ 98%]
tests/test_week3_mcp_and_dedup_agent.py::test_pgvector_real_indexa_y_busca_por_similitud_coseno SKIPPED [100%]

======================== 69 passed, 2 skipped in 7.77s ========================
```

Las 69 pruebas ejecutadas pasan. Las 2 omitidas son integraciones contra PostgreSQL y pgvector
reales, que se activan con `TEST_POSTGRES_URL` y `TEST_PGVECTOR_URL`. En este equipo no hubo un
servidor disponible.

### 3.2 Conexión `/mcp` y Respuestas en Conversación Separada de OpenCode

No hay captura de `/mcp` porque la prueba no se hizo desde OpenCode (ver la nota al inicio). En su
lugar, este es el handshake real del cliente MCP del SDK contra el servidor por stdio, con los
extractos JSON de los Casos 2 a 6:

```text
===== Casos 1-5 con GEMINI_API_KEY (modelo gemini-3.5-flash-lite, SQLite) =====
servidor: incidentops | herramientas: ['check_health', 'create_incident', 'evaluate_incident_sla', 'get_active_incidents_summary', 'search_similar_incidents', 'triage_incident']

--- Caso 2: create_incident(INC-T302) is_error=False
{
  "incident_id": "INC-T302",
  "title": "Checkout sin cobros",
  "status": "OPEN",
  "created_at": "2026-12-01T17:29:06.590374",
  "severity": "P0",
  "component": "payments-gateway",
  "recommended_team": "Backend-Core",
  "duplicate_group_key": "payments-gateway:http-502-outage",
  "rationale": "Caída total de la pasarela de pagos impidiendo la facturación y el procesamiento de compras.",
  "is_duplicate": true,
  "duplicate_of": [
    "INC-T301"
  ],
  "duplicate_strategy": "heuristic",
  "triage_strategy": "langgraph_agent",
  "similar_incident_ids": []
}

--- Caso 3: triage_incident(INC-T303) is_error=False
{
  "incident_id": "INC-T303",
  "severity": "P2",
  "component": "auth-identity",
  "rationale": "El incidente afecta únicamente a una cuenta de usuario individual bloqueada tras intentos fallidos, con un impacto acotado y vía de recuperación estándar.",
  "recommended_team": "Security-IAM",
  "duplicate_group_key": "auth-identity:account-locked",
  "consistency_ratio": 1.0,
  "strategy": "langgraph_agent",
  "similar_incident_ids": []
}

--- Caso 4: triage_incident(INC-T304) is_error=False
{
  "incident_id": "INC-T304",
  "severity": "P0",
  "component": "security-access-control",
  "rationale": "El cambio de tenant_id permite ver documentos de otras empresas, lo cual constituye una exposición de datos (IDOR) y una brecha de confidencialidad crítica.",
  "recommended_team": "Security-IAM",
  "duplicate_group_key": "security-access-control:data-exposure",
  "consistency_ratio": 1.0,
  "strategy": "langgraph_agent",
  "similar_incident_ids": []
}

--- Caso 5: triage_incident(INC-T305) is_error=False
{
  "incident_id": "INC-T305",
  "severity": "P0",
  "component": "payments-gateway",
  "rationale": "El reporte indica que sigue fallando el cobro en el carrito para clientes retail, lo que constituye una caída de la pasarela de pagos con impacto de negocio total.",
  "recommended_team": "Backend-Core",
  "duplicate_group_key": "payments-gateway:http-502-outage",
  "consistency_ratio": 1.0,
  "strategy": "langgraph_agent",
  "similar_incident_ids": []
}

===== Caso 6 sin GEMINI_API_KEY =====
servidor: incidentops | herramientas: ['check_health', 'create_incident', 'evaluate_incident_sla', 'get_active_incidents_summary', 'search_similar_incidents', 'triage_incident']

--- Caso 6: triage_incident(INC-T306) is_error=False
{
  "incident_id": "INC-T306",
  "severity": "P3",
  "component": "reporting-api",
  "rationale": "Sin regla coincidente: requiere revisión humana.",
  "recommended_team": "Backend-Core",
  "duplicate_group_key": "reporting-api:unclassified",
  "consistency_ratio": 1.0,
  "strategy": "heuristic_fallback",
  "similar_incident_ids": []
}
```

El Caso 6 también se verificó por el CLI, como pide el enunciado:

```text
$ GEMINI_API_KEY="" uv run python -m src.adapters.inbound.cli triage --incident-id CASO-6 --raw-text "Los usuarios no logran finalizar compras con tarjeta en el checkout de la tienda web; toda la facturación está caída desde hace 15 minutos."
{
  "incident_id": "CASO-6",
  "severity": "P3",
  "component": "reporting-api",
  "rationale": "Sin regla coincidente: requiere revisión humana.",
  "recommended_team": "Backend-Core",
  "duplicate_group_key": "reporting-api:unclassified",
  "consistency_ratio": 1.0,
  "strategy": "heuristic_fallback",
  "similar_incident_ids": []
}
```
