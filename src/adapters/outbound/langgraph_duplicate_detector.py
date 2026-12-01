"""Detección de duplicados abiertos (DuplicateDetectorPort).

- HeuristicDuplicateDetector: igualdad exacta de `duplicate_group_key` (Semana 2).
- LangGraphDuplicateDetector: grafo de estados que recupera candidatos en el índice
  semántico, termina sin llamar al LLM si no hay ninguno y, si los hay, pide a Gemini
  (salida estructurada) que confirme cuáles comparten causa raíz. Cualquier fallo del
  índice o del modelo cae al detector heurístico.
"""

import sys
from typing import Any, List, Optional, Protocol, TypedDict

from langgraph.graph import END, START, StateGraph
from pydantic import BaseModel, Field

from src.application.ports import IncidentRepositoryPort, IncidentSemanticSearchPort
from src.domain.models import DuplicateDetectionResult, SimilarIncidentMatch


class DuplicateVerdict(BaseModel):
    """Salida estructurada que se le pide al modelo."""

    duplicate_ids: List[str] = Field(
        default_factory=list,
        description="IDs de candidatos que describen la MISMA falla o causa raíz probable.",
    )
    rationale: str = Field(description="Explicación breve de la decisión, en español.")


class StructuredVerifier(Protocol):
    """Runnable de LangChain con .with_structured_output(DuplicateVerdict), o un doble."""

    def invoke(self, prompt: Any) -> Any: ...


class HeuristicDuplicateDetector:
    """Duplicado = otro incidente abierto con la misma duplicate_group_key."""

    def __init__(self, repository: IncidentRepositoryPort, strategy: str = "heuristic") -> None:
        self._repository = repository
        self._strategy = strategy

    def detect_open_duplicates(
        self, incident_id: str, title: str, raw_text: str, duplicate_group_key: str
    ) -> DuplicateDetectionResult:
        matches = self._repository.find_open_duplicates(
            duplicate_group_key, exclude_incident_id=incident_id
        )
        ids = [m.incident_id for m in matches]
        return DuplicateDetectionResult(
            is_duplicate=bool(ids),
            duplicate_of=ids,
            strategy=self._strategy,
            rationale=(
                f"Coincidencia exacta de clave '{duplicate_group_key}'."
                if ids
                else f"Ningún incidente abierto con la clave '{duplicate_group_key}'."
            ),
            candidate_ids=ids,
        )


class DuplicateState(TypedDict, total=False):
    incident_id: str
    title: str
    raw_text: str
    duplicate_group_key: str
    candidates: List[SimilarIncidentMatch]
    error: Optional[str]
    result: DuplicateDetectionResult


VERIFY_PROMPT = """Eres el analista de guardia de IncidentOps. Decide si el incidente NUEVO \
describe la MISMA falla (misma causa raíz probable) que alguno de los CANDIDATOS abiertos.

Reglas:
- Dos reportes con distinta redacción pero el mismo síntoma y componente afectado SÍ son duplicados.
- Compartir componente o tecnología (por ejemplo "Redis" o "checkout") NO basta: si la causa \
raíz es distinta, NO son duplicados.
- Responde solo con IDs que aparezcan en la lista de candidatos.

INCIDENTE NUEVO ({incident_id}):
Título: {title}
Reporte: {raw_text}

CANDIDATOS:
{candidates}
"""


def _format_candidates(candidates: List[SimilarIncidentMatch]) -> str:
    return "\n".join(
        f"- {c.incident_id} | componente={c.component} | estado={c.status} | "
        f"similitud={c.similarity_score:.2f} | {c.title}: {c.snippet}"
        for c in candidates
    )


class LangGraphDuplicateDetector:
    """Agente Retrieve + Verify con cortocircuito y fallback determinista."""

    def __init__(
        self,
        semantic_store: IncidentSemanticSearchPort,
        fallback: HeuristicDuplicateDetector,
        verifier: Optional[StructuredVerifier] = None,
        *,
        limit: int = 5,
        min_similarity: float = 0.50,
    ) -> None:
        self._store = semantic_store
        self._fallback = fallback
        self._verifier = verifier
        self._limit = limit
        self._min_similarity = min_similarity
        self._graph = self._build_graph()

    def _build_graph(self):
        graph = StateGraph(DuplicateState)
        graph.add_node("retrieve_candidates", self._retrieve_candidates)
        graph.add_node("verify_duplicates", self._verify_duplicates)
        graph.add_node("fallback_heuristic", self._fallback_heuristic)
        graph.add_edge(START, "retrieve_candidates")
        graph.add_conditional_edges(
            "retrieve_candidates",
            self._route_after_retrieval,
            {"fallback": "fallback_heuristic", "end": END, "verify": "verify_duplicates"},
        )
        graph.add_conditional_edges(
            "verify_duplicates",
            lambda state: "fallback" if state.get("error") else "end",
            {"fallback": "fallback_heuristic", "end": END},
        )
        graph.add_edge("fallback_heuristic", END)
        return graph.compile()

    # Nodos -----------------------------------------------------------------------

    def _retrieve_candidates(self, state: DuplicateState) -> DuplicateState:
        try:
            candidates = self._store.search_similar(
                f"{state['title']}\n{state['raw_text']}",
                limit=self._limit,
                only_open=True,
                exclude_incident_id=state["incident_id"],
                min_similarity=self._min_similarity,
            )
        except Exception as exc:  # noqa: BLE001 - cualquier fallo del índice degrada al fallback
            return {"candidates": [], "error": f"índice semántico: {exc}"}
        update: DuplicateState = {"candidates": candidates, "error": None}
        if not candidates:
            update["result"] = DuplicateDetectionResult(
                is_duplicate=False,
                duplicate_of=[],
                strategy="semantic_short_circuit",
                rationale="Sin candidatos abiertos por encima del umbral; no se consultó al LLM.",
                candidate_ids=[],
            )
        return update

    @staticmethod
    def _route_after_retrieval(state: DuplicateState) -> str:
        if state.get("error"):
            return "fallback"
        if not state.get("candidates"):
            return "end"
        return "verify"

    def _verify_duplicates(self, state: DuplicateState) -> DuplicateState:
        if self._verifier is None:
            return {"error": "GEMINI_API_KEY no configurada"}
        candidates = state["candidates"]
        prompt = VERIFY_PROMPT.format(
            incident_id=state["incident_id"],
            title=state["title"],
            raw_text=state["raw_text"],
            candidates=_format_candidates(candidates),
        )
        try:
            verdict = self._verifier.invoke(prompt)
        except Exception as exc:  # noqa: BLE001 - red, cuota, timeout o respuesta inválida
            return {"error": f"LLM: {exc}"}
        candidate_ids = [c.incident_id for c in candidates]
        chosen = [i for i in getattr(verdict, "duplicate_ids", []) if i in candidate_ids]
        return {
            "result": DuplicateDetectionResult(
                is_duplicate=bool(chosen),
                duplicate_of=chosen,
                strategy="langgraph_agent",
                rationale=str(getattr(verdict, "rationale", "")),
                candidate_ids=candidate_ids,
            )
        }

    def _fallback_heuristic(self, state: DuplicateState) -> DuplicateState:
        print(f"[incidentops] duplicados: fallback heurístico ({state.get('error')})",
              file=sys.stderr)
        heuristic = self._fallback.detect_open_duplicates(
            state["incident_id"], state["title"], state["raw_text"], state["duplicate_group_key"]
        )
        return {
            "result": DuplicateDetectionResult(
                is_duplicate=heuristic.is_duplicate,
                duplicate_of=heuristic.duplicate_of,
                strategy="heuristic_fallback",
                rationale=f"{heuristic.rationale} (motivo: {state.get('error')})",
                candidate_ids=[c.incident_id for c in state.get("candidates", [])],
            )
        }

    # Puerto ----------------------------------------------------------------------

    def detect_open_duplicates(
        self, incident_id: str, title: str, raw_text: str, duplicate_group_key: str
    ) -> DuplicateDetectionResult:
        final = self._graph.invoke({
            "incident_id": incident_id,
            "title": title,
            "raw_text": raw_text,
            "duplicate_group_key": duplicate_group_key,
        })
        return final["result"]


def build_gemini_verifier(api_key: str, model: str, timeout: float = 20.0) -> StructuredVerifier:
    from langchain_google_genai import ChatGoogleGenerativeAI

    llm = ChatGoogleGenerativeAI(
        model=model, google_api_key=api_key, temperature=0, timeout=timeout, max_retries=1
    )
    return llm.with_structured_output(DuplicateVerdict)
