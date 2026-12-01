"""Dobles de prueba deterministas para la Semana 3 (sin red, sin Docker, sin Gemini)."""

import math
import unicodedata
from dataclasses import dataclass, field
from types import SimpleNamespace
from typing import Callable, Dict, List, Optional, Sequence

from src.domain.models import SimilarIncidentMatch

# Embedder de "conceptos": cada dimensión cuenta palabras de un mismo tema. Basta para que
# reportes parafraseados queden cerca y temas distintos queden lejos, como con un modelo real.
CONCEPTS: Dict[str, Sequence[str]] = {
    "pagos": ("pago", "pagos", "cobro", "cobros", "tarjeta", "checkout", "compra", "compras",
              "pasarela", "gateway", "carrito", "facturacion"),
    "redis": ("redis", "cache", "jwt", "tokens", "sesion", "sesiones", "memoria", "pool"),
    "lentitud": ("lento", "lenta", "tarda", "segundos", "dashboard"),
    "cuenta": ("cuenta", "usuario", "bloqueado", "bloqueada", "intentos"),
    "fuga": ("tenant_id", "company_id", "empresas", "organizacion", "documentos"),
}


def _normalize(text: str) -> List[str]:
    text = unicodedata.normalize("NFD", text.lower())
    text = "".join(ch for ch in text if unicodedata.category(ch) != "Mn")
    return [w.strip(".,;:!?()\"'") for w in text.split()]


def concept_embedding(text: str, dimensions: int = len(CONCEPTS)) -> List[float]:
    words = _normalize(text)
    vector = [float(sum(words.count(w) for w in vocab)) for vocab in CONCEPTS.values()]
    return vector + [0.0] * (dimensions - len(vector))


def cosine(a: Sequence[float], b: Sequence[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b))
    norm = math.sqrt(sum(x * x for x in a)) * math.sqrt(sum(y * y for y in b))
    return dot / norm if norm else 0.0


class ConceptEmbeddings:
    """Implementa embed_documents/embed_query (interfaz de LangChain) con conceptos."""

    def __init__(self, dimensions: int = len(CONCEPTS)) -> None:
        self.dimensions = dimensions

    def embed_documents(self, texts: List[str]) -> List[List[float]]:
        return [concept_embedding(t, self.dimensions) for t in texts]

    def embed_query(self, text: str) -> List[float]:
        return concept_embedding(text, self.dimensions)


@dataclass
class InMemorySemanticStore:
    """Doble de IncidentSemanticSearchPort con similitud coseno en Python."""

    fail_on_search: bool = False
    fail_on_index: bool = False
    records: Dict[str, dict] = field(default_factory=dict)
    searches: List[dict] = field(default_factory=list)

    def index_incident(self, incident_id, title, raw_text, component, status) -> None:
        if self.fail_on_index:
            raise ConnectionError("cuota de embeddings agotada")
        self.records[incident_id] = {
            "title": title, "raw_text": raw_text, "component": component, "status": status,
            "vector": concept_embedding(f"{title}\n{raw_text}"),
        }

    def search_similar(self, query_text, limit=5, only_open=True, exclude_incident_id=None,
                       min_similarity=0.45) -> List[SimilarIncidentMatch]:
        self.searches.append({"query": query_text, "limit": limit, "only_open": only_open,
                              "exclude": exclude_incident_id, "min": min_similarity})
        if self.fail_on_search:
            raise ConnectionError("pgvector no responde")
        query = concept_embedding(query_text)
        matches = []
        for incident_id, rec in self.records.items():
            if incident_id == exclude_incident_id:
                continue
            if only_open and rec["status"] not in ("OPEN", "IN_PROGRESS", "ESCALATION_REQUIRED"):
                continue
            score = cosine(query, rec["vector"])
            if score >= min_similarity:
                matches.append(SimilarIncidentMatch(
                    incident_id, rec["title"], rec["component"], rec["status"],
                    round(score, 4), rec["raw_text"][:160],
                ))
        matches.sort(key=lambda m: (-m.similarity_score, m.incident_id))
        return matches[:limit]


class FakeStructuredLLM:
    """Doble de `ChatGoogleGenerativeAI(...).with_structured_output(...)`.

    `responder` recibe el prompt y devuelve el objeto estructurado (o lanza una excepción).
    """

    def __init__(self, responder: Callable[[str], object]) -> None:
        self._responder = responder
        self.prompts: List[str] = []

    @property
    def calls(self) -> int:
        return len(self.prompts)

    def invoke(self, prompt):
        self.prompts.append(str(prompt))
        return self._responder(str(prompt))


def verdict(duplicate_ids: Optional[List[str]] = None, rationale: str = "doble de prueba"):
    return SimpleNamespace(duplicate_ids=duplicate_ids or [], rationale=rationale)


def failing(exc: Exception) -> Callable[[str], object]:
    def _raise(_prompt: str) -> object:
        raise exc
    return _raise
