"""Utilidades compartidas por los runners de evaluación."""

import json
import os
from pathlib import Path
from typing import Dict, List, Mapping, Sequence

DEFAULT_TRACKING_URI = "http://localhost:5000"
DATASETS_DIR = Path(__file__).resolve().parent / "datasets"


def load_golden(filename: str) -> List[dict]:
    return json.loads((DATASETS_DIR / filename).read_text(encoding="utf-8"))


def to_mlflow_records(cases: Sequence[dict]) -> List[dict]:
    """mlflow.genai.evaluate espera [{"inputs": ..., "expectations": ...}, ...]."""
    return [{"inputs": c["inputs"], "expectations": c["expectations"]} for c in cases]


def configure_mlflow(experiment_name: str, tracking_uri: str | None = None) -> str:
    import mlflow

    uri = tracking_uri or os.environ.get("MLFLOW_TRACKING_URI") or DEFAULT_TRACKING_URI
    mlflow.set_tracking_uri(uri)
    mlflow.set_experiment(experiment_name)
    # LangGraph ejecuta los nodos en hilos: el auto-tracing de Gemini crearía trazas sueltas
    # (sin el span de predict_fn). Lo apagamos y trazamos predict_fn de forma explícita.
    mlflow.autolog(disable=True)
    # La cuota gratuita de Gemini es por minuto: pocas filas en paralelo evitan errores 429.
    os.environ.setdefault("MLFLOW_GENAI_EVAL_MAX_WORKERS", "2")
    return uri


def traced(fn):
    """Envuelve predict_fn en un span raíz con sus inputs y outputs."""
    import mlflow

    return mlflow.trace(fn, name="predict_fn", span_type="AGENT")


def format_summary(summary: Mapping[str, Mapping[str, float]], metric_names: Sequence[str]) -> str:
    """Tabla de texto: una fila por corrida y una columna por métrica */mean."""
    header = ["corrida"] + list(metric_names)
    rows: List[List[str]] = []
    for run_name, metrics in summary.items():
        row = [run_name]
        for name in metric_names:
            value = metrics.get(name)
            row.append("-" if value is None else f"{value:.3f}")
        rows.append(row)
    widths = [max(len(r[i]) for r in [header] + rows) for i in range(len(header))]
    lines = [" | ".join(h.ljust(w) for h, w in zip(header, widths)),
             "-+-".join("-" * w for w in widths)]
    lines += [" | ".join(c.ljust(w) for c, w in zip(r, widths)) for r in rows]
    return "\n".join(lines)


def mean_metrics(metrics: Mapping[str, float]) -> Dict[str, float]:
    return {k: v for k, v in metrics.items() if k.endswith("/mean")}


def feedback_means(feedback_values: Mapping[str, Sequence[object]]) -> Dict[str, float]:
    """{scorer: ["yes", "no", ...]} -> {"scorer/mean": proporción de "yes"}; ignora errores."""
    means = {}
    for name, values in feedback_values.items():
        valid = [v for v in values if v in ("yes", "no", True, False)]
        if valid:
            means[f"{name}/mean"] = sum(v in ("yes", True) for v in valid) / len(valid)
    return means


def backfill_mean_metrics(run_id: str, experiment_id: str) -> Dict[str, float]:
    """Calcula */mean desde los Feedback guardados en las trazas y registra los que falten.

    MLflow 3.18 guarda los veredictos de make_judge en cada traza pero, en este entorno, no
    siempre registra su agregado; así la métrica del juez queda en la corrida igual que las demás.
    """
    import mlflow
    from mlflow.entities import Feedback

    values: Dict[str, List[object]] = {}
    for trace in mlflow.search_traces(locations=[experiment_id], run_id=run_id,
                                      return_type="list"):
        for assessment in trace.info.assessments or []:
            if isinstance(assessment, Feedback) and getattr(assessment, "error", None) is None:
                values.setdefault(assessment.name, []).append(assessment.value)
    existing = mlflow.get_run(run_id).data.metrics
    means = feedback_means(values)
    client = mlflow.MlflowClient()
    for key, value in means.items():
        if key not in existing:
            client.log_metric(run_id, key, value)
    return {**mean_metrics(existing), **{k: v for k, v in means.items() if k not in existing}}
