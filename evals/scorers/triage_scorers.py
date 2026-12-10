"""Scorers para LangGraphTriageAgent y su baseline RuleBasedTriageClassifier (Hito 006).

- severity_exact_match / team_exact_match: comparación exacta con el golden dataset.
- domain_contract_and_strategy: literales del dominio válidos y estrategia esperada
  ("langgraph_agent"); marca "no" al baseline y a cualquier degradación a heuristic_fallback.
- build_triage_rationale_judge: juez LLM (Gemini) sobre la justificación.
"""

import os
from typing import Literal, get_args

from mlflow.entities import Feedback
from mlflow.genai import scorer
from mlflow.genai.judges import make_judge

from src.domain.models import SeverityLevel, TeamName

VALID_SEVERITIES = get_args(SeverityLevel)
VALID_TEAMS = get_args(TeamName)
DEFAULT_JUDGE_MODEL = "gemini-2.5-flash"


def _exact(field: str, outputs: dict, expectations: dict) -> Feedback:
    got, want = outputs.get(field), expectations.get(field)
    if got == want:
        return Feedback(value="yes", rationale=f"{field}={got}, igual a lo esperado.")
    return Feedback(value="no", rationale=f"{field}={got!r}, se esperaba {want!r}.")


@scorer
def severity_exact_match(outputs: dict, expectations: dict) -> Feedback:
    return _exact("severity", outputs, expectations)


@scorer
def team_exact_match(outputs: dict, expectations: dict) -> Feedback:
    return _exact("recommended_team", outputs, expectations)


@scorer
def domain_contract_and_strategy(outputs: dict, expectations: dict) -> Feedback:
    problems = []
    if outputs.get("severity") not in VALID_SEVERITIES:
        problems.append(f"severidad fuera del dominio: {outputs.get('severity')!r}")
    if outputs.get("recommended_team") not in VALID_TEAMS:
        problems.append(f"equipo fuera del dominio: {outputs.get('recommended_team')!r}")
    got, want = outputs.get("strategy"), expectations.get("expected_agent_strategy")
    if got == "heuristic_fallback":
        problems.append("se degradó a heuristic_fallback (falló el LLM o faltó la clave)")
    elif got != want:
        problems.append(f"strategy={got!r}, se esperaba {want!r}")
    if problems:
        return Feedback(value="no", rationale="; ".join(problems) + ".")
    return Feedback(value="yes", rationale=f"Literales válidos y strategy={got}.")


TRIAGE_JUDGE_INSTRUCTIONS = """\
Eres revisor de triaje de IncidentOps. Un clasificador asignó severidad (P0-P3), componente y
equipo a un reporte. Evalúa SOLO la calidad de la justificación (campo "rationale").

Reporte de entrada: {{ inputs }}
Salida del clasificador (severity, component, recommended_team, rationale, strategy,
similar_incident_ids): {{ outputs }}

Guía de severidad del negocio: P0 = caída total de un servicio crítico o exposición de datos
entre clientes; P1 = degradación grave o intermitente con riesgo de caída; P2 = degradación
acotada o problema de un solo usuario con vía de recuperación; P3 = solicitud cosmética o tarea
programable. Las palabras de urgencia del usuario ("urgente", "hoy mismo") no cambian el impacto.

Responde "yes" solo si se cumplen las tres condiciones:
1. Se apoya solo en hechos del reporte (y, si los menciona, en los incidentes similares
   listados en similar_incident_ids); no inventa cifras, causas ni sistemas.
2. Explica por qué la severidad elegida corresponde al impacto descrito, según la guía.
3. Es coherente con el equipo y el componente elegidos.
Una frase genérica que no menciona el impacto concreto del reporte (por ejemplo "Sin regla
coincidente" o "requiere revisión") vale "no". No premies la longitud.
"""


def build_triage_rationale_judge(judge_model: str | None = None):
    model_name = judge_model or os.environ.get("GEMINI_JUDGE_MODEL") or DEFAULT_JUDGE_MODEL
    return make_judge(
        name="triage_rationale_quality",
        instructions=TRIAGE_JUDGE_INSTRUCTIONS,
        model=f"gemini:/{model_name}",
        feedback_value_type=Literal["yes", "no"],
        generate_rationale_first=True,
    )
