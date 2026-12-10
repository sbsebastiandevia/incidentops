"""Vuelve a correr el juez sobre las trazas de una corrida ya evaluada (sin repetir predict_fn).

Sirve cuando el juez falló por cuota: guarda el nuevo Feedback en la misma traza y registra el
*/mean. Uso:
  uv run --env-file .env python -m evals.rejudge_run --experiment incidentops-triage-evals \
      --run-name triage_langgraph_agent --judge-model gemini-3.5-flash-lite
"""

import argparse
import os
from typing import List, Optional

from evals.common import DEFAULT_TRACKING_URI, backfill_mean_metrics

JUDGES = {
    "incidentops-triage-evals": ("evals.scorers.triage_scorers", "build_triage_rationale_judge"),
    "incidentops-dedup-evals": ("evals.scorers.dedup_scorers", "build_dedup_rationale_judge"),
}


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--experiment", required=True, choices=sorted(JUDGES))
    parser.add_argument("--run-name", required=True)
    parser.add_argument("--judge-model", required=True)
    args = parser.parse_args(argv)

    import importlib

    import mlflow
    from mlflow.entities import AssessmentSource, AssessmentSourceType, Expectation

    mlflow.set_tracking_uri(os.environ.get("MLFLOW_TRACKING_URI") or DEFAULT_TRACKING_URI)
    module, builder = JUDGES[args.experiment]
    judge = getattr(importlib.import_module(module), builder)(args.judge_model)
    experiment = mlflow.get_experiment_by_name(args.experiment)
    runs = mlflow.search_runs([experiment.experiment_id],
                              filter_string=f"tags.mlflow.runName = '{args.run_name}' "
                                            "and attributes.status = 'FINISHED'",
                              order_by=["attributes.start_time DESC"], max_results=1)
    run_id = runs.iloc[0]["run_id"]
    new_name = f"{judge.name}"
    for trace in mlflow.search_traces(locations=[experiment.experiment_id], run_id=run_id,
                                      return_type="list"):
        span = next((s for s in trace.data.spans if s.name == "predict_fn"), None)
        if span is None:
            continue
        expectations = {a.name: a.value for a in trace.info.assessments or []
                        if isinstance(a, Expectation)}
        feedback = judge(inputs=span.inputs, outputs=span.outputs, expectations=expectations)
        mlflow.log_feedback(
            trace_id=trace.info.trace_id, name=new_name, value=feedback.value,
            rationale=feedback.rationale,
            source=AssessmentSource(source_type=AssessmentSourceType.LLM_JUDGE,
                                    source_id=f"gemini:/{args.judge_model}"),
        )
        print(span.inputs.get("incident_id"), feedback.value, "|", feedback.rationale)
    print(backfill_mean_metrics(run_id, experiment.experiment_id))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
