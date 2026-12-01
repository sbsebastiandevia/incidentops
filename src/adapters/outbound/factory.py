"""Composición de adaptadores secundarios: repositorio por DATABASE_URL (ADR-004) e
IncidentService listo para los adaptadores primarios (REST, CLI y MCP)."""

import os
from typing import Mapping, Optional

from src.adapters.outbound.sqlite_repository import SQLiteIncidentRepository
from src.application.ports import IncidentRepositoryPort
from src.application.services import IncidentService

DEFAULT_DATABASE_URL = "sqlite:///:memory:"
_SQLITE_PREFIX = "sqlite:///"
_POSTGRES_PREFIXES = ("postgresql://", "postgres://")


def is_postgres_url(database_url: Optional[str]) -> bool:
    return (database_url or "").strip().startswith(_POSTGRES_PREFIXES)


def create_repository(database_url: Optional[str] = None) -> IncidentRepositoryPort:
    """Crea el repositorio correspondiente a la URL (por defecto SQLite en memoria).

    - `postgresql://...` o `postgres://...` → PostgresIncidentRepository (psycopg).
    - `sqlite:///<ruta>` o `sqlite:///:memory:` → SQLiteIncidentRepository.
    """
    url = (database_url or "").strip() or DEFAULT_DATABASE_URL
    if url.startswith(_POSTGRES_PREFIXES):
        # Import diferido: psycopg solo se carga cuando realmente se usa PostgreSQL.
        from src.adapters.outbound.postgres_repository import PostgresIncidentRepository

        return PostgresIncidentRepository(url)
    if url.startswith(_SQLITE_PREFIX):
        return SQLiteIncidentRepository(url[len(_SQLITE_PREFIX):] or ":memory:")
    raise ValueError(
        f"DATABASE_URL no soportada: {url!r}. Use postgresql://..., sqlite:///<ruta> "
        "o sqlite:///:memory:"
    )


DEFAULT_GEMINI_MODEL = "gemini-3.5-flash-lite"
DEFAULT_GEMINI_EMBEDDING_MODEL = "gemini-embedding-001"


def create_incident_service(
    database_url: Optional[str] = None, env: Optional[Mapping[str, str]] = None
) -> IncidentService:
    """Arma IncidentService para los adaptadores primarios (REST, CLI y MCP).

    - PostgreSQL + GEMINI_API_KEY: PgVectorIncidentSemanticStore + LangGraphDuplicateDetector
      (con HeuristicDuplicateDetector como fallback).
    - SQLite o sin GEMINI_API_KEY: HeuristicDuplicateDetector y sin índice semántico.
    """
    from src.adapters.outbound.langgraph_duplicate_detector import (
        HeuristicDuplicateDetector,
        LangGraphDuplicateDetector,
        build_gemini_verifier,
    )

    env = os.environ if env is None else env
    url = database_url if database_url is not None else env.get("DATABASE_URL")
    repository = create_repository(url)
    api_key = (env.get("GEMINI_API_KEY") or "").strip()

    if not (is_postgres_url(url) and api_key):
        return IncidentService(repository, duplicate_detector=HeuristicDuplicateDetector(repository))

    from src.adapters.outbound.pgvector_semantic_store import PgVectorIncidentSemanticStore

    chat_model = (env.get("GEMINI_MODEL") or "").strip() or DEFAULT_GEMINI_MODEL
    embedding_model = (
        (env.get("GEMINI_EMBEDDING_MODEL") or "").strip() or DEFAULT_GEMINI_EMBEDDING_MODEL
    )
    semantic_store = PgVectorIncidentSemanticStore(
        url.strip(), api_key=api_key, model=embedding_model
    )
    detector = LangGraphDuplicateDetector(
        semantic_store,
        fallback=HeuristicDuplicateDetector(repository),
        verifier=build_gemini_verifier(api_key, chat_model),
    )
    return IncidentService(repository, semantic_store=semantic_store, duplicate_detector=detector)
