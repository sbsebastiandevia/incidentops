"""Trazas opcionales con MLflow (Semana 5).

Apagado por defecto (MLFLOW_TRACING_ENABLED=false) para que pytest y CI no toquen mlflow.
Vive en adaptadores outbound: el dominio y la aplicación nunca lo importan.
"""

import os
import sys
from typing import Any, Mapping, Optional

_configured = False


def is_mlflow_tracing_enabled() -> bool:
    return os.environ.get("MLFLOW_TRACING_ENABLED", "false").strip().lower() in ("1", "true", "yes")


def configure_mlflow_tracing(tracking_uri: Optional[str] = None,
                             experiment_name: Optional[str] = None) -> bool:
    """Activa el autolog de LangChain una sola vez. Devuelve True si quedó activo."""
    global _configured
    if not is_mlflow_tracing_enabled():
        return False
    try:
        import mlflow

        uri = tracking_uri or os.environ.get("MLFLOW_TRACKING_URI")
        if uri:
            mlflow.set_tracking_uri(uri)
        if experiment_name:
            mlflow.set_experiment(experiment_name)
        if not _configured:
            mlflow.langchain.autolog(log_traces=True, silent=True)
            _configured = True
        return True
    except Exception as exc:  # noqa: BLE001 - las trazas nunca deben tumbar el servicio
        print(f"[incidentops] no se pudo activar tracing: {exc}", file=sys.stderr)
        return False


def record_trace_attributes(attributes: Mapping[str, Any]) -> None:
    """Pega atributos al span activo si hay uno. Si no hay tracing, no hace nada."""
    if not is_mlflow_tracing_enabled():
        return
    try:
        import mlflow

        span = mlflow.get_current_active_span()
        if span is None:
            return
        clean = {k: v if isinstance(v, (str, int, float, bool)) else str(v)
                 for k, v in attributes.items()}
        span.set_attributes(clean)
    except Exception as exc:  # noqa: BLE001
        print(f"[incidentops] no se pudieron guardar atributos de traza: {exc}", file=sys.stderr)
