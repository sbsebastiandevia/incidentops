"""Índice semántico de incidentes en PostgreSQL + pgvector (IncidentSemanticSearchPort).

Embeddings con Gemini (`gemini-embedding-001`, reducido a 768 dimensiones) a través de
langchain-google-genai. La similitud es coseno: 1 - (embedding <=> consulta).

Como el repositorio PostgreSQL, abre una conexión corta por operación y crea el esquema
de forma perezosa: construir el adaptador no se conecta ni llama a Gemini.
"""

from contextlib import contextmanager
from typing import Any, Iterator, List, Optional, Protocol

import psycopg
from pgvector import Vector
from pgvector.psycopg import register_vector
from psycopg.rows import dict_row

from src.domain.models import IncidentStatus, SimilarIncidentMatch

EMBEDDING_DIMENSIONS = 768
DEFAULT_EMBEDDING_MODEL = "gemini-embedding-001"
OPEN_STATUSES = ("OPEN", "IN_PROGRESS", "ESCALATION_REQUIRED")
SNIPPET_CHARS = 160


class EmbeddingsProvider(Protocol):
    """Subconjunto de la interfaz Embeddings de LangChain que usa este adaptador."""

    def embed_documents(self, texts: List[str]) -> List[List[float]]: ...

    def embed_query(self, text: str) -> List[float]: ...


def build_gemini_embeddings(
    api_key: str, model: str = DEFAULT_EMBEDDING_MODEL
) -> EmbeddingsProvider:
    from langchain_google_genai import GoogleGenerativeAIEmbeddings

    return GoogleGenerativeAIEmbeddings(
        model=model,
        google_api_key=api_key,
        output_dimensionality=EMBEDDING_DIMENSIONS,
    )


def _snippet(text: str) -> str:
    text = " ".join(text.split())
    return text if len(text) <= SNIPPET_CHARS else text[: SNIPPET_CHARS - 1] + "…"


class PgVectorIncidentSemanticStore:
    """Implementa IncidentSemanticSearchPort sobre la tabla `incident_embeddings`."""

    def __init__(
        self,
        dsn: str,
        embeddings: Optional[EmbeddingsProvider] = None,
        *,
        api_key: Optional[str] = None,
        model: str = DEFAULT_EMBEDDING_MODEL,
        connect_timeout: int = 3,
    ) -> None:
        if embeddings is None and not api_key:
            raise ValueError("Se requiere un proveedor de embeddings o GEMINI_API_KEY.")
        self._dsn = dsn
        self._embeddings = embeddings
        self._api_key = api_key
        self._model = model
        self._connect_timeout = connect_timeout
        self._schema_ready = False

    @property
    def embeddings(self) -> EmbeddingsProvider:
        if self._embeddings is None:
            self._embeddings = build_gemini_embeddings(self._api_key or "", self._model)
        return self._embeddings

    @contextmanager
    def _session(self) -> Iterator[psycopg.Connection]:
        with psycopg.connect(
            self._dsn, row_factory=dict_row, connect_timeout=self._connect_timeout
        ) as conn:
            if not self._schema_ready:
                # La extensión debe existir (y confirmarse) antes de registrar el tipo vector.
                conn.execute("CREATE EXTENSION IF NOT EXISTS vector")
                conn.commit()
                register_vector(conn)
                self._create_schema(conn)
                self._schema_ready = True
            else:
                register_vector(conn)
            yield conn

    @staticmethod
    def _create_schema(conn: psycopg.Connection) -> None:
        conn.execute(
            f"""
            CREATE TABLE IF NOT EXISTS incident_embeddings (
                incident_id TEXT PRIMARY KEY,
                title TEXT NOT NULL,
                raw_text TEXT NOT NULL,
                component TEXT NOT NULL,
                status TEXT NOT NULL,
                embedding vector({EMBEDDING_DIMENSIONS}) NOT NULL
            )
            """
        )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_incident_embeddings_hnsw "
            "ON incident_embeddings USING hnsw (embedding vector_cosine_ops)"
        )
        conn.commit()

    def index_incident(
        self,
        incident_id: str,
        title: str,
        raw_text: str,
        component: str,
        status: IncidentStatus,
    ) -> None:
        vector = self.embeddings.embed_documents([f"{title}\n{raw_text}"])[0]
        with self._session() as conn:
            conn.execute(
                """
                INSERT INTO incident_embeddings
                    (incident_id, title, raw_text, component, status, embedding)
                VALUES (%s, %s, %s, %s, %s, %s)
                ON CONFLICT (incident_id) DO UPDATE SET
                    title = EXCLUDED.title,
                    raw_text = EXCLUDED.raw_text,
                    component = EXCLUDED.component,
                    status = EXCLUDED.status,
                    embedding = EXCLUDED.embedding
                """,
                (incident_id, title, raw_text, component, status, Vector(vector)),
            )

    def search_similar(
        self,
        query_text: str,
        limit: int = 5,
        only_open: bool = True,
        exclude_incident_id: Optional[str] = None,
        min_similarity: float = 0.45,
    ) -> List[SimilarIncidentMatch]:
        query = Vector(self.embeddings.embed_query(query_text))
        conditions = ["1 - (embedding <=> %(q)s::vector) >= %(min)s"]
        params: dict[str, Any] = {"q": query, "min": min_similarity, "limit": limit}
        if only_open:
            conditions.append("status = ANY(%(open)s)")
            params["open"] = list(OPEN_STATUSES)
        if exclude_incident_id:
            conditions.append("incident_id <> %(exclude)s")
            params["exclude"] = exclude_incident_id
        sql = (
            "SELECT incident_id, title, raw_text, component, status, "
            "1 - (embedding <=> %(q)s::vector) AS similarity_score "
            "FROM incident_embeddings WHERE " + " AND ".join(conditions) + " "
            "ORDER BY embedding <=> %(q)s::vector LIMIT %(limit)s"
        )
        with self._session() as conn:
            rows = conn.execute(sql, params).fetchall()
        return [
            SimilarIncidentMatch(
                incident_id=row["incident_id"],
                title=row["title"],
                component=row["component"],
                status=row["status"],
                similarity_score=round(float(row["similarity_score"]), 4),
                snippet=_snippet(row["raw_text"]),
            )
            for row in rows
        ]
