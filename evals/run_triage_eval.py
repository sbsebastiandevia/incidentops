"""Evaluación en MLflow 3: RuleBasedTriageClassifier vs. LangGraphTriageAgent (Hito 006).

Uso:
  uv run --env-file .env python -m evals.run_triage_eval              # con juez LLM
  uv run --env-file .env python -m evals.run_triage_eval --skip-judge # solo deterministas

Prepara db-eval (TRUNCATE + 8 incidentes con pgvector) y ejecuta dos corridas nombradas en el
experimento "incidentops-triage-evals". El agente usa PgVectorIncidentSemanticStore sobre
db-eval como memoria de incidentes similares. No toca la base de la aplicación ni src/.
"""

import argparse
import os
import sys
from typing import Any, Callable, Dict, List, Optional

from evals.common import (
    backfill_mean_metrics,
    configure_mlflow,
    format_summary,
    load_golden,
    mean_metrics,
    to_mlflow_records,
    traced,
)
from evals.scorers.triage_scorers import (
    build_triage_rationale_judge,
    domain_contract_and_strategy,
    severity_exact_match,
    team_exact_match,
)

EXPERIMENT_NAME = "incidentops-triage-evals"
BASELINE_RUN = "triage_rules_baseline"
AGENT_RUN = "triage_langgraph_agent"
BASELINE_STRATEGY = "heuristic_baseline"
METRICS = (
    "severity_exact_match/mean",
    "team_exact_match/mean",
    "domain_contract_and_strategy/mean",
    "triage_rationale_quality/mean",
)


def load_triage_dataset() -> List[dict]:
    return to_mlflow_records(load_golden("triage_golden.json"))


def make_predict_fn(classifier: Any) -> Callable[..., dict]:
    """predict_fn(incident_id, raw_text): las llaves de inputs del golden dataset."""

    def predict_fn(incident_id: str, raw_text: str) -> dict:
        result = classifier.classify(incident_id, raw_text)
        return {
            "severity": result.severity,
            "component": result.component,
            "recommended_team": result.recommended_team,
            "duplicate_group_key": result.duplicate_group_key,
            "rationale": result.rationale,
            "strategy": result.strategy,
            "similar_incident_ids": list(result.similar_incident_ids),
        }

    return predict_fn


def build_classifiers(environment: Any, triage_model: Any) -> Dict[str, Any]:
    """Las dos corridas. triage_model es el modelo estructurado de Gemini (o un doble)."""
    from src.adapters.outbound.langgraph_triage_agent import (
        LangGraphTriageAgent,
        RuleBasedTriageClassifier,
    )

    # La guía escribe strategy_name=...; en este repositorio el parámetro se llama strategy.
    return {
        BASELINE_RUN: RuleBasedTriageClassifier(strategy=BASELINE_STRATEGY),
        AGENT_RUN: LangGraphTriageAgent(triage_model, semantic_store=environment.semantic_store),
    }


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--skip-judge", action="store_true",
                        help="solo scorers deterministas (sin juez LLM)")
    parser.add_argument("--only", choices=[BASELINE_RUN, AGENT_RUN], default=None,
                        help="ejecutar solo una de las dos corridas")
    args = parser.parse_args(argv)

    import mlflow

    from evals.seed_corpus import prepare_eval_environment

    api_key = (os.environ.get("GEMINI_API_KEY") or "").strip()
    if not api_key:
        print("Falta GEMINI_API_KEY.", file=sys.stderr)
        return 1
    chat_model = os.environ.get("GEMINI_MODEL") or "gemini-3.5-flash-lite"
    judge_model = os.environ.get("GEMINI_JUDGE_MODEL") or "gemini-2.5-flash"
    uri = configure_mlflow(EXPERIMENT_NAME)

    environment = prepare_eval_environment()
    print(f"db-eval sembrada con {len(environment.seeded_ids)} incidentes; MLflow en {uri}")

    data = load_triage_dataset()
    scorers = [severity_exact_match, team_exact_match, domain_contract_and_strategy]
    if not args.skip_judge:
        scorers.append(build_triage_rationale_judge(judge_model))

    summary: Dict[str, Dict[str, float]] = {}
    from src.adapters.outbound.langgraph_triage_agent import build_gemini_triage_model

    classifiers = build_classifiers(environment, build_gemini_triage_model(api_key, chat_model))
    for run_name, classifier in classifiers.items():
        if args.only and run_name != args.only:
            continue
        with mlflow.start_run(run_name=run_name):
            mlflow.log_params({
                "classifier": type(classifier).__name__,
                "gemini_model": chat_model if run_name == AGENT_RUN else "n/a",
                "judge_model": "skipped" if args.skip_judge else judge_model,
                "semantic_store": "pgvector db-eval" if run_name == AGENT_RUN else "n/a",
                "cases": len(data),
            })
            result = mlflow.genai.evaluate(
                data=data, predict_fn=traced(make_predict_fn(classifier)), scorers=scorers
            )
            experiment_id = mlflow.get_experiment_by_name(EXPERIMENT_NAME).experiment_id
            summary[run_name] = {**mean_metrics(result.metrics),
                                 **backfill_mean_metrics(result.run_id, experiment_id)}
            print(f"[{run_name}] run_id={result.run_id}")

    print("\nResumen comparativo (" + EXPERIMENT_NAME + "):")
    print(format_summary(summary, METRICS))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
