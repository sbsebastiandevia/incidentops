"""Evaluación en MLflow 3: HeuristicDuplicateDetector vs. LangGraphDuplicateDetector.

Uso:
  uv run --env-file .env python -m evals.run_dedup_eval              # con juez LLM
  uv run --env-file .env python -m evals.run_dedup_eval --skip-judge # solo deterministas

Prepara db-eval (TRUNCATE + 8 incidentes con pgvector) y ejecuta dos corridas nombradas en el
experimento "incidentops-dedup-evals". No toca la base de la aplicación ni nada de src/.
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
from evals.scorers.dedup_scorers import (
    build_dedup_rationale_judge,
    duplicate_decision_exact,
    short_circuit_strategy,
)

EXPERIMENT_NAME = "incidentops-dedup-evals"
BASELINE_RUN = "dedup_heuristic_baseline"
AGENT_RUN = "dedup_langgraph_agent"
METRICS = (
    "duplicate_decision_exact/mean",
    "short_circuit_strategy/mean",
    "dedup_rationale_groundedness/mean",
)


def load_dedup_dataset() -> List[dict]:
    return to_mlflow_records(load_golden("dedup_golden.json"))


def make_predict_fn(detector: Any) -> Callable[..., dict]:
    """predict_fn con las 4 llaves de inputs (mlflow.genai.evaluate llama predict_fn(**inputs))."""

    def predict_fn(incident_id: str, title: str, raw_text: str,
                   duplicate_group_key: str) -> dict:
        result = detector.detect_open_duplicates(incident_id, title, raw_text,
                                                 duplicate_group_key)
        return {
            "is_duplicate": result.is_duplicate,
            "duplicate_of": list(result.duplicate_of),
            "strategy": result.strategy,
            "rationale": result.rationale,
            "candidate_ids": list(result.candidate_ids),
        }

    return predict_fn


def build_detectors(environment: Any, api_key: str, chat_model: str) -> Dict[str, Any]:
    from src.adapters.outbound.langgraph_duplicate_detector import (
        HeuristicDuplicateDetector,
        LangGraphDuplicateDetector,
        build_gemini_verifier,
    )

    return {
        BASELINE_RUN: HeuristicDuplicateDetector(environment.repository),
        AGENT_RUN: LangGraphDuplicateDetector(
            environment.semantic_store,
            fallback=HeuristicDuplicateDetector(environment.repository),
            verifier=build_gemini_verifier(api_key, chat_model),
        ),
    }


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--skip-judge", action="store_true",
                        help="solo scorers deterministas (sin juez LLM)")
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

    data = load_dedup_dataset()
    scorers = [duplicate_decision_exact, short_circuit_strategy]
    if not args.skip_judge:
        scorers.append(build_dedup_rationale_judge(judge_model))

    summary: Dict[str, Dict[str, float]] = {}
    for run_name, detector in build_detectors(environment, api_key, chat_model).items():
        with mlflow.start_run(run_name=run_name):
            mlflow.log_params({
                "detector": type(detector).__name__,
                "gemini_model": chat_model if run_name == AGENT_RUN else "n/a",
                "judge_model": "skipped" if args.skip_judge else judge_model,
                "embedding_model": os.environ.get("GEMINI_EMBEDDING_MODEL",
                                                  "gemini-embedding-001"),
                "cases": len(data),
            })
            result = mlflow.genai.evaluate(
                data=data, predict_fn=traced(make_predict_fn(detector)), scorers=scorers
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
