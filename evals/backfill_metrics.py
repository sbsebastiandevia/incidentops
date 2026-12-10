"""Registra los */mean que falten (p. ej. el del juez) en las corridas ya terminadas.

Uso: uv run --env-file .env python -m evals.backfill_metrics --experiment incidentops-dedup-evals
"""

import argparse
import os
from typing import List, Optional

from evals.common import DEFAULT_TRACKING_URI, backfill_mean_metrics


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--experiment", required=True)
    args = parser.parse_args(argv)

    import mlflow

    mlflow.set_tracking_uri(os.environ.get("MLFLOW_TRACKING_URI") or DEFAULT_TRACKING_URI)
    experiment = mlflow.get_experiment_by_name(args.experiment)
    if experiment is None:
        raise SystemExit(f"No existe el experimento {args.experiment!r}.")
    frame = mlflow.search_runs([experiment.experiment_id], order_by=["attributes.start_time DESC"])
    seen = set()
    for _, row in frame.iterrows():
        name = row.get("tags.mlflow.runName")
        if name in seen or row["status"] != "FINISHED":
            continue
        seen.add(name)
        metrics = backfill_mean_metrics(row["run_id"], experiment.experiment_id)
        print(name, row["run_id"], {k: round(v, 3) for k, v in sorted(metrics.items())})
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
