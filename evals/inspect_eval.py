"""Inspector de experimentos de MLflow desde la terminal (sin abrir la UI en :5000).

Uso:
  uv run --env-file .env python -m evals.inspect_eval --experiment incidentops-dedup-evals
  uv run --env-file .env python -m evals.inspect_eval --experiment incidentops-triage-evals \
      --run-name triage_langgraph_agent --output evals/triage_report.md

Toma la corrida más reciente de cada run_name, imprime la tabla de métricas */mean y el
detalle caso por caso (salida, rationale, expectativas y cada Feedback de scorers y juez).
render_experiment_markdown() es una función pura para poder probarla offline.
"""

import argparse
import json
import os
import sys
from typing import Any, Dict, List, Optional, Sequence

from evals.common import DEFAULT_TRACKING_URI


def _cell(value: Any) -> str:
    text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)
    return " ".join(str(text).split()).replace("|", "\\|")


def render_experiment_markdown(experiment_name: str, runs: Sequence[dict],
                               cases_by_run: Dict[str, List[dict]]) -> str:
    """runs: [{"run_name", "run_id", "metrics": {...}}]; cases_by_run: run_name -> casos.

    Cada caso: {"incident_id", "inputs", "outputs", "expectations",
                "feedbacks": [{"name", "value", "rationale"}]}.
    """
    metric_names = sorted({m for r in runs for m in r.get("metrics", {}) if m.endswith("/mean")})
    lines = [f"# Reporte de evaluación: `{experiment_name}`", "",
             "## Métricas por corrida (más reciente de cada nombre)", ""]
    lines.append("| Corrida | " + " | ".join(f"`{m}`" for m in metric_names) + " |")
    lines.append("| :--- | " + " | ".join(":---:" for _ in metric_names) + " |")
    for run in runs:
        values = [run.get("metrics", {}).get(m) for m in metric_names]
        cells = ["-" if v is None else f"{v:.3f}" for v in values]
        lines.append(f"| `{run['run_name']}` | " + " | ".join(cells) + " |")

    for run in runs:
        name = run["run_name"]
        lines += ["", f"## Detalle caso por caso: `{name}` (run_id `{run.get('run_id', '')}`)"]
        cases = sorted(cases_by_run.get(name, []), key=lambda c: c.get("incident_id") or "")
        if not cases:
            lines += ["", "_Sin trazas registradas para esta corrida._"]
        for case in cases:
            outputs = case.get("outputs") or {}
            lines += ["", f"### {case.get('incident_id') or '(sin id)'}", ""]
            fields = {k: v for k, v in outputs.items() if k != "rationale"}
            lines.append(f"- **Salida**: {_cell(fields)}")
            lines.append(f"- **Rationale del sistema**: {_cell(outputs.get('rationale', ''))}")
            lines.append(f"- **Esperado**: {_cell(case.get('expectations') or {})}")
            lines += ["", "| Feedback | Valor | Rationale |", "| :--- | :---: | :--- |"]
            for fb in sorted(case.get("feedbacks", []), key=lambda f: f.get("name", "")):
                lines.append(f"| `{fb.get('name')}` | {_cell(fb.get('value'))} | "
                             f"{_cell(fb.get('rationale') or '')} |")
    return "\n".join(lines) + "\n"


# --- Lectura desde MLflow -------------------------------------------------------------

def _maybe_json(value: Any) -> Any:
    if isinstance(value, str):
        try:
            return json.loads(value)
        except ValueError:
            return value
    return value


def trace_to_case(trace: Any) -> dict:
    """Convierte un mlflow.entities.Trace en el dict que usa render_experiment_markdown."""
    from mlflow.entities import Expectation, Feedback

    span = next((s for s in trace.data.spans if s.name == "predict_fn"), None)
    if span is not None:
        inputs, outputs = span.inputs or {}, span.outputs or {}
    else:
        inputs = _maybe_json(getattr(trace.data, "request", None)) or {}
        outputs = _maybe_json(getattr(trace.data, "response", None)) or {}
    if isinstance(inputs, dict) and "inputs" in inputs and len(inputs) == 1:
        inputs = inputs["inputs"]
    expectations: Dict[str, Any] = {}
    feedbacks: List[dict] = []
    for assessment in getattr(trace.info, "assessments", None) or []:
        if isinstance(assessment, Expectation):
            expectations[assessment.name] = _maybe_json(assessment.value)
        elif isinstance(assessment, Feedback):
            error = getattr(assessment, "error", None)
            feedbacks.append({
                "name": assessment.name,
                "value": assessment.value if error is None else
                f"error: {getattr(error, 'error_message', error)}",
                "rationale": assessment.rationale,
            })
    incident_id = inputs.get("incident_id") if isinstance(inputs, dict) else None
    return {"incident_id": incident_id, "inputs": inputs, "outputs": outputs,
            "expectations": expectations, "feedbacks": feedbacks}


def collect_experiment(experiment_name: str, run_name: Optional[str] = None):
    import mlflow

    experiment = mlflow.get_experiment_by_name(experiment_name)
    if experiment is None:
        raise SystemExit(f"No existe el experimento {experiment_name!r}.")
    frame = mlflow.search_runs(experiment_ids=[experiment.experiment_id],
                               order_by=["attributes.start_time DESC"])
    runs: List[dict] = []
    seen = set()
    for _, row in frame.iterrows():
        name = row.get("tags.mlflow.runName")
        if not name or name in seen or (run_name and name != run_name):
            continue
        seen.add(name)
        metrics = {c[len("metrics."):]: float(row[c]) for c in frame.columns
                   if c.startswith("metrics.") and row[c] == row[c]}  # descarta NaN
        runs.append({"run_name": name, "run_id": row["run_id"], "metrics": metrics})
    runs.sort(key=lambda r: r["run_name"])
    cases_by_run = {}
    for run in runs:
        traces = mlflow.search_traces(locations=[experiment.experiment_id], run_id=run["run_id"],
                                      return_type="list")
        # Solo las trazas de filas evaluadas (las que traen expectativas del golden dataset).
        cases = [trace_to_case(t) for t in traces]
        cases_by_run[run["run_name"]] = [c for c in cases if c["expectations"]]
    return runs, cases_by_run


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Inspecciona un experimento de MLflow.")
    parser.add_argument("--experiment", default="incidentops-dedup-evals")
    parser.add_argument("--run-name", default=None)
    parser.add_argument("--tracking-uri", default=None)
    parser.add_argument("--output", default=None, help="ruta para guardar el reporte Markdown")
    args = parser.parse_args(argv)

    import mlflow

    mlflow.set_tracking_uri(args.tracking_uri or os.environ.get("MLFLOW_TRACKING_URI")
                            or DEFAULT_TRACKING_URI)
    runs, cases_by_run = collect_experiment(args.experiment, args.run_name)
    report = render_experiment_markdown(args.experiment, runs, cases_by_run)
    if args.output:
        with open(args.output, "w", encoding="utf-8") as handle:
            handle.write(report)
        print(f"Reporte guardado en {args.output}", file=sys.stderr)
    print(report)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
