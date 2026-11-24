"""Selección del adaptador de persistencia a partir de DATABASE_URL (ADR-004)."""

from typing import Optional

from src.adapters.outbound.sqlite_repository import SQLiteIncidentRepository
from src.application.ports import IncidentRepositoryPort

DEFAULT_DATABASE_URL = "sqlite:///:memory:"
_SQLITE_PREFIX = "sqlite:///"
_POSTGRES_PREFIXES = ("postgresql://", "postgres://")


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
