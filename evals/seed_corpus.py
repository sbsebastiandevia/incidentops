"""Corpus semilla aislado para las evaluaciones (base db-eval, puerto 5433).

Siembra los 8 incidentes canónicos de data/sample_incidents.json en la base de evaluación
(repositorio PostgreSQL + índice pgvector) y deja fuera a INC-1006 e INC-1008, que se usan como
incidentes entrantes en el golden dataset de duplicados.

Uso: uv run --env-file .env python -m evals.seed_corpus
"""

import json
import os
import sys
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, List, Mapping, Optional
from urllib.parse import urlparse

from src.domain.models import Incident
from src.domain.triage_rules import classify_incident_report

PROJECT_ROOT = Path(__file__).resolve().parent.parent
SAMPLE_PATH = PROJECT_ROOT / "data" / "sample_incidents.json"

SEED_IDS = (
    "INC-1001", "INC-1002", "INC-1003", "INC-1004",
    "INC-1005", "INC-1007", "INC-1009", "INC-1010",
)
# Reservados como consultas: INC-1006 (duplicado léxico de INC-1001) e INC-1008
# (duplicado parafraseado de INC-1003).
QUERY_IDS = ("INC-1006", "INC-1008")

TITLES = {
    "INC-1001": "Gateway de pagos responde HTTP 502",
    "INC-1002": "Cuenta de usuario bloqueada",
    "INC-1003": "Dashboard de reportes históricos lento",
    "INC-1004": "Cambiar color del botón exportar CSV",
    "INC-1005": "Pool de conexiones de PostgreSQL al 94%",
    "INC-1007": "Facturas de otra organización visibles en el PDF",
    "INC-1009": "Exportación mensual a Excel lenta",
    "INC-1010": "Rotación del certificado TLS de staging",
}

EVAL_TABLES = ("incident_embeddings", "incidents")


@dataclass(frozen=True)
class SeedIncident:
    incident_id: str
    title: str
    raw_text: str
    component: str
    severity: str
    recommended_team: str
    duplicate_group_key: str
    status: str
    created_at: datetime

    def to_incident(self) -> Incident:
        return Incident(
            incident_id=self.incident_id,
            title=self.title,
            component=self.component,
            severity=self.severity,  # type: ignore[arg-type]
            status=self.status,  # type: ignore[arg-type]
            created_at=self.created_at,
            recommended_team=self.recommended_team,  # type: ignore[arg-type]
            duplicate_group_key=self.duplicate_group_key,
        )


def _database_name(url: str) -> str:
    return urlparse(url).path.lstrip("/")


def resolve_eval_database_url(env: Optional[Mapping[str, str]] = None) -> str:
    """Devuelve EVAL_DATABASE_URL solo si apunta a una base de evaluación segura.

    Exige esquema PostgreSQL, nombre de base terminado en `_eval` y que no sea DATABASE_URL.
    Cualquier otro caso lanza ValueError antes de tocar una base.
    """
    env = os.environ if env is None else env
    url = (env.get("EVAL_DATABASE_URL") or "").strip()
    if not url:
        raise ValueError("EVAL_DATABASE_URL no está definida (debe apuntar a db-eval, :5433).")
    if not url.startswith(("postgresql://", "postgres://")):
        raise ValueError("EVAL_DATABASE_URL debe ser PostgreSQL (postgresql://...).")
    db_name = _database_name(url)
    if not db_name.endswith("_eval"):
        raise ValueError(
            f"La base {db_name!r} no termina en _eval; se rechaza para no tocar datos reales."
        )
    app_url = (env.get("DATABASE_URL") or "").strip()
    if app_url and app_url.rstrip("/") == url.rstrip("/"):
        raise ValueError("EVAL_DATABASE_URL no puede ser igual a DATABASE_URL.")
    return url


def reset_eval_tables(eval_dsn: str) -> List[str]:
    """Vacía incident_embeddings e incidents en db-eval (si existen). Devuelve las truncadas."""
    import psycopg

    resolve_eval_database_url({"EVAL_DATABASE_URL": eval_dsn})  # misma guarda, por si acaso
    truncated = []
    with psycopg.connect(eval_dsn, connect_timeout=5) as conn:
        for table in EVAL_TABLES:
            exists = conn.execute("SELECT to_regclass(%s)", (f"public.{table}",)).fetchone()
            if exists and exists[0]:
                conn.execute(f"TRUNCATE TABLE {table}")  # nombre fijo de EVAL_TABLES
                truncated.append(table)
    return truncated


def load_seed_corpus(sample_path: Path = SAMPLE_PATH) -> List[SeedIncident]:
    """Lee el JSON y arma los 8 incidentes canónicos con metadatos de las reglas del dominio."""
    items = {i["id"]: i for i in json.loads(Path(sample_path).read_text(encoding="utf-8"))}
    corpus = []
    for incident_id in SEED_IDS:
        item = items[incident_id]
        triage = classify_incident_report(incident_id, item["raw_text"])
        corpus.append(SeedIncident(
            incident_id=incident_id,
            title=TITLES[incident_id],
            raw_text=item["raw_text"],
            component=triage.component,
            severity=triage.severity,
            recommended_team=triage.recommended_team,
            duplicate_group_key=triage.duplicate_group_key,
            status="OPEN",
            created_at=datetime.fromisoformat(item["created_at"]),
        ))
    return corpus


def seed_eval_corpus(repository: Any, semantic_store: Any = None,
                     sample_path: Path = SAMPLE_PATH) -> List[str]:
    """Guarda los 8 incidentes en el repositorio y, si hay índice, los indexa. Devuelve IDs."""
    ids = []
    for seed in load_seed_corpus(sample_path):
        repository.save_incident(seed.to_incident())
        if semantic_store is not None:
            semantic_store.index_incident(
                seed.incident_id, seed.title, seed.raw_text, seed.component, seed.status
            )
        ids.append(seed.incident_id)
    return ids


@dataclass
class EvalEnvironment:
    dsn: str
    repository: Any
    semantic_store: Any
    seeded_ids: List[str]


def prepare_eval_environment(env: Optional[Mapping[str, str]] = None,
                             embeddings: Any = None) -> EvalEnvironment:
    """Valida EVAL_DATABASE_URL, limpia db-eval y siembra el corpus con pgvector real."""
    from src.adapters.outbound.factory import create_repository
    from src.adapters.outbound.pgvector_semantic_store import PgVectorIncidentSemanticStore

    env = os.environ if env is None else env
    dsn = resolve_eval_database_url(env)
    reset_eval_tables(dsn)
    repository = create_repository(dsn)
    store = PgVectorIncidentSemanticStore(
        dsn,
        embeddings=embeddings,
        api_key=(env.get("GEMINI_API_KEY") or "").strip() or None,
        model=(env.get("GEMINI_EMBEDDING_MODEL") or "").strip() or "gemini-embedding-001",
    )
    ids = seed_eval_corpus(repository, store)
    return EvalEnvironment(dsn=dsn, repository=repository, semantic_store=store, seeded_ids=ids)


def main() -> int:
    if not (os.environ.get("GEMINI_API_KEY") or "").strip():
        print("Falta GEMINI_API_KEY (se necesita para los embeddings).", file=sys.stderr)
        return 1
    try:
        dsn = resolve_eval_database_url()
    except ValueError as exc:
        print(f"EVAL_DATABASE_URL inválida: {exc}", file=sys.stderr)
        return 1
    environment = prepare_eval_environment()
    print(f"Base de evaluación: {_database_name(dsn)} ({urlparse(dsn).hostname}:"
          f"{urlparse(dsn).port})")
    print(f"Incidentes indexados en db-eval ({len(environment.seeded_ids)}):")
    for incident_id in environment.seeded_ids:
        print(f"  - {incident_id}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
