"""Scorers para LangGraphDuplicateDetector y su baseline heurístico.

- duplicate_decision_exact: decisión y lista de duplicados iguales a las esperadas.
- short_circuit_strategy: el agente usó la estrategia correcta (cortocircuito sin LLM en
  incidentes únicos, agente en el resto) y no se degradó a heuristic_fallback.
- build_dedup_rationale_judge: juez LLM (Gemini) sobre la justificación.

Nota: en este repositorio el agente marca strategy="langgraph_agent" (Semana 3). La guía
lo llama "langgraph_semantic_agent"; usamos el nombre real del código.
"""

import os
from typing import Literal

from mlflow.entities import Feedback
from mlflow.genai import scorer
from mlflow.genai.judges import make_judge

AGENT_STRATEGY = "langgraph_agent"
SHORT_CIRCUIT = "semantic_short_circuit"
FALLBACK = "heuristic_fallback"
DEFAULT_JUDGE_MODEL = "gemini-2.5-flash"


@scorer
def duplicate_decision_exact(outputs: dict, expectations: dict) -> Feedback:
    got_flag = bool(outputs.get("is_duplicate"))
    want_flag = bool(expectations.get("is_duplicate"))
    got_ids = set(outputs.get("duplicate_of") or [])
    want_ids = set(expectations.get("duplicate_of") or [])
    if got_flag == want_flag and got_ids == want_ids:
        return Feedback(value="yes", rationale=(
            f"Coincide: is_duplicate={got_flag} y duplicate_of={sorted(got_ids)}."))
    problems = []
    if got_flag != want_flag:
        problems.append(f"is_duplicate={got_flag} (se esperaba {want_flag})")
    if got_ids != want_ids:
        problems.append(f"duplicate_of={sorted(got_ids)} (se esperaba {sorted(want_ids)})")
    return Feedback(value="no", rationale="No coincide: " + "; ".join(problems) + ".")


@scorer
def short_circuit_strategy(outputs: dict, expectations: dict) -> Feedback:
    got = outputs.get("strategy")
    if got == FALLBACK:
        return Feedback(value="no", rationale=(
            "Se degradó a heuristic_fallback: el índice o el LLM fallaron."))
    want = SHORT_CIRCUIT if expectations.get("expected_agent_strategy") == SHORT_CIRCUIT \
        else AGENT_STRATEGY
    if got == want:
        return Feedback(value="yes", rationale=f"Estrategia esperada: {got}.")
    return Feedback(value="no", rationale=f"Estrategia {got!r}, se esperaba {want!r}.")


DEDUP_JUDGE_INSTRUCTIONS = """\
Eres revisor de incidentes de IncidentOps. Un detector decidió si un incidente nuevo duplica a
incidentes abiertos. Evalúa SOLO la calidad de la justificación (campo "rationale").

Incidente nuevo y su contexto: {{ inputs }}
Salida del detector (is_duplicate, duplicate_of, strategy, rationale, candidate_ids): {{ outputs }}
Respuesta de referencia: {{ expectations }}

Responde "yes" solo si se cumplen las tres condiciones:
1. El rationale es coherente con la decisión tomada (is_duplicate y duplicate_of).
2. Cita síntomas que aparecen en el reporte y no inventa causas, cifras ni componentes.
3. Distingue un duplicado real (misma falla o causa raíz) de un parecido superficial
   (misma tecnología o palabra suelta, como "pago" o "PostgreSQL").
Si el rationale es genérico (por ejemplo solo dice que la clave coincide o que no hubo
candidatos) y la decisión es incorrecta frente a la referencia, responde "no".
No premies la longitud: una justificación corta y precisa vale más que una larga y vaga.
"""


def build_dedup_rationale_judge(judge_model: str | None = None):
    model_name = judge_model or os.environ.get("GEMINI_JUDGE_MODEL") or DEFAULT_JUDGE_MODEL
    return make_judge(
        name="dedup_rationale_groundedness",
        instructions=DEDUP_JUDGE_INSTRUCTIONS,
        model=f"gemini:/{model_name}",
        feedback_value_type=Literal["yes", "no"],
        generate_rationale_first=True,
    )
