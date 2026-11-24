"""Selección del adaptador de persistencia a partir de DATABASE_URL."""

from typing import Optional

from src.adapters.outbound.sqlite_repository import SQLiteIncidentRepository
from src.application.ports import IncidentRepositoryPort

DEFAULT_DATABASE_URL = "sqlite:///:memory:"
_SQLITE_PREFIX = "sqlite:///"


def create_repository(database_url: Optional[str] = None) -> IncidentRepositoryPort:
    """Crea el repositorio correspondiente a la URL (por defecto SQLite en memoria)."""
    url = (database_url or "").strip() or DEFAULT_DATABASE_URL
    if url.startswith(_SQLITE_PREFIX):
        return SQLiteIncidentRepository(url[len(_SQLITE_PREFIX):] or ":memory:")
    raise ValueError(
        f"DATABASE_URL no soportada: {url!r}. Use sqlite:///<ruta> o sqlite:///:memory:"
    )
