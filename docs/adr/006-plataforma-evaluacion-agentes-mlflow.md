# ADR-006: Plataforma de evaluación de agentes con MLflow 3 autohospedado

- **Estado**: Aceptado
- **Fecha**: 2026-12-09
- **Autor(es)**: Sebastián Morales (Grupo 4, ISIA), redactado con Kiro siguiendo la skill `adr-writer`
- **Reemplaza a**: ninguno (complementa ADR-004 y ADR-005)

---

## 1. Contexto y Problema

Desde la Semana 3 IncidentOps tiene dos agentes LangGraph con Gemini: el detector de duplicados
y el agente de triaje (ADR-005). Las pruebas de `tests/` solo verifican el cableado con dobles
(un LLM falso y un índice en memoria), así que no dicen si el agente real clasifica mejor que las
reglas, ni si sus justificaciones tienen sentido. Hasta ahora lo comprobamos a mano con 5 o 6
casos por MCP, y eso no se puede repetir ni comparar entre versiones.

Necesitamos decidir **dónde y con qué herramienta se evalúan los agentes**. La decisión es
estructural porque define un servicio nuevo en `docker-compose.yml`, una dependencia nueva y
una frontera nueva en el código. Restricciones:

- `src/domain/` y `src/application/` no pueden depender de librerías de evaluación (Constitución,
  principios I y II); Ruff ya bloquea imports con `TID251`.
- Las evaluaciones no pueden tocar los datos de la base operativa `db` (puerto 5432).
- Todo tiene que correr en un portátil de estudiante, sin licencias pagas ni cuentas externas
  aparte de la clave gratuita de Google AI Studio.
- El juez LLM tiene que poder usar Gemini, que es el proveedor que ya tenemos.

---

## 2. Opciones Consideradas

1. **Opción A — MLflow 3 autohospedado** (`ghcr.io/mlflow/mlflow:v3.18.0`, un contenedor con
   volumen SQLite bajo `profiles: ["eval"]`, junto a una base `db-eval` aislada):
   - *Ventajas*: un solo contenedor liviano. Licencia Apache 2.0, sin funciones bloqueadas. Un
     solo SDK trae `mlflow.genai.evaluate()`, los scorers en código (`@scorer`) y los jueces con
     `make_judge`, que acepta `gemini:/<modelo>` con `GEMINI_API_KEY` sin librerías puente. La UI
     compara corridas lado a lado.
   - *Desventajas*: la dependencia `mlflow` es pesada (trae pandas, scikit-learn, etc.). La parte
     GenAI de MLflow 3 es reciente y su API cambia entre versiones menores. Con SQLite el servidor
     aguanta mal varios workers escribiendo a la vez.
2. **Opción B — LangSmith** (con `openevals` / `agentevals`):
   - *Ventajas*: es la herramienta nativa del ecosistema LangChain/LangGraph y evalúa
     trayectorias del agente paso a paso. `openevals` y `agentevals` son MIT.
   - *Desventajas*: el plan gratuito (Developer, 5.000 trazas al mes) solo existe en la nube, y el
     autohospedaje es un complemento Enterprise pago que pide Kubernetes/Helm. Rompe la restricción
     de no depender de cuentas externas ni de licencias.
3. **Opción C — Arize Phoenix**:
   - *Ventajas*: también es un contenedor liviano (`arizephoenix/phoenix`), sobre OpenTelemetry,
     con datasets y experimentos en la UI.
   - *Desventajas*: licencia Elastic License 2.0 (source-available, no open source). Para evaluar
     hay que combinar varios paquetes (`phoenix-client`, `phoenix-evals`, `openinference-*`).
4. **Opción D — Langfuse autohospedado**:
   - *Ventajas*: núcleo MIT y una UI muy completa, parecida a LangSmith (datasets, experimentos,
     prompts y LLM-as-a-Judge).
   - *Desventajas*: su Compose levanta 6 o 7 contenedores (web, worker, PostgreSQL, ClickHouse,
     Redis y MinIO). En un portátil consume demasiada RAM para lo que necesitamos.

---

## 3. Decisión Arquitectónica

Elegimos la **Opción A: MLflow 3 autohospedado**. Es la única que cumple las cuatro
restricciones a la vez: corre en un contenedor, es open source sin partes pagas, no pide
cuentas externas y llama a Gemini directamente como juez.

Cómo queda la frontera:

- Todo el código de evaluación vive en `evals/`, fuera de `src/`. `evals/` puede importar los
  adaptadores de `src/adapters/outbound/` para armar lo que va a medir, pero nada de `src/`
  importa `evals/` ni `mlflow`. Ruff (`TID251`) prohíbe `mlflow` en `src/domain/`,
  `src/application/` y `src/adapters/inbound/`.
- `db-eval` (`pgvector/pgvector:pg16`, puerto 5433, base `incidentops_eval`) y `mlflow`
  (puerto 5000) solo arrancan con `--profile eval`. `docker compose up -d` sigue levantando solo
  `db` y `api`.
- El corpus de evaluación se siembra en `db-eval` en cada corrida. Una guarda rechaza cualquier
  URL que no termine en `_eval` o que sea igual a `DATABASE_URL`.

```mermaid
flowchart LR
    subgraph src["src/ (producción)"]
        domain["domain/"]
        application["application/"]
        inbound["adapters/inbound/<br/>REST · CLI · MCP"]
        outbound["adapters/outbound/<br/>agentes LangGraph, pgvector"]
    end
    subgraph evals["evals/ (solo evaluación)"]
        runners["run_*_eval.py<br/>seed_corpus.py"]
        scorers["scorers/ + datasets/"]
    end
    subgraph default["docker compose (perfil por defecto)"]
        api[(api :8000)]
        db[(db :5432<br/>incidentops)]
    end
    subgraph evalprofile["docker compose --profile eval"]
        dbeval[(db-eval :5433<br/>incidentops_eval)]
        mlflow[(mlflow :5000)]
    end
    inbound --> application --> domain
    outbound --> application
    api --- inbound
    outbound --> db
    runners --> outbound
    runners --> scorers
    runners --> dbeval
    runners --> mlflow
```

---

## 4. Consecuencias y Trade-offs

- **Positivas**:
  - Podemos comparar el baseline determinista contra el agente con los mismos casos y ver la
    diferencia en números, no en impresiones. Si un cambio en un prompt empeora algo, se nota.
  - El núcleo hexagonal no cambia: `mlflow` queda bloqueado por Ruff y el código de producción no
    sabe que existe la evaluación.
  - La base operativa queda fuera de peligro: la evaluación tiene su propio contenedor, su
    puerto y su volumen, y la guarda de `_eval` impide equivocarse de URL.
- **Negativas / Trade-offs**:
  - `mlflow` agrega unas 60 dependencias al entorno de `uv`, aunque solo se usen en `evals/`.
  - El juez LLM consume la misma cuota gratuita de Gemini que el agente. Con 10 casos y dos
    corridas ya aparecen errores 503 por alta demanda, y hay que limitar el paralelismo.
  - El juez es un modelo probabilístico. Sus veredictos se auditan a mano contra un humano de
    vez en cuando (matriz de confusión), no se toman como verdad.
  - Si después queremos evaluar trayectorias completas del agente (qué herramienta llamó y en qué
    orden), MLflow lo permite con trazas, pero LangSmith/`agentevals` lo hace más directo.
    Habría que revisarlo en otro ADR.
