"""Puertos secundarios: lo que la aplicación necesita de la infraestructura."""

from typing import List, Optional, Protocol, runtime_checkable

from src.domain.models import (
    DuplicateDetectionResult,
    Incident,
    IncidentStatus,
    SimilarIncidentMatch,
    TriageResult,
)


@runtime_checkable
class IncidentRepositoryPort(Protocol):
    """Persistencia de incidentes. Cada motor de base de datos implementa este contrato."""

    def save_incident(self, incident: Incident) -> None:
        """Inserta el incidente o actualiza el existente con el mismo identificador."""
        ...

    def get_incident(self, incident_id: str) -> Optional[Incident]:
        """Devuelve el incidente o None si no existe."""
        ...

    def find_open_duplicates(
        self, duplicate_group_key: str, exclude_incident_id: str
    ) -> List[Incident]:
        """Incidentes no resueltos con la misma clave de duplicados, excluyendo uno."""
        ...

    def list_active_incidents(self, component: Optional[str] = None) -> List[Incident]:
        """Incidentes OPEN o IN_PROGRESS, opcionalmente de un solo componente."""
        ...

    def check_health(self) -> bool:
        """True si la base de datos responde."""
        ...


@runtime_checkable
class IncidentSemanticSearchPort(Protocol):
    """Índice semántico de incidentes (embeddings + similitud coseno)."""

    def index_incident(
        self,
        incident_id: str,
        title: str,
        raw_text: str,
        component: str,
        status: IncidentStatus,
    ) -> None:
        """Inserta o actualiza el vector del incidente."""
        ...

    def search_similar(
        self,
        query_text: str,
        limit: int = 5,
        only_open: bool = True,
        exclude_incident_id: Optional[str] = None,
        min_similarity: float = 0.45,
    ) -> List[SimilarIncidentMatch]:
        """Incidentes más parecidos al texto, ordenados de mayor a menor similitud."""
        ...


@runtime_checkable
class TriageClassifierPort(Protocol):
    """Clasifica un reporte (severidad, componente, equipo y clave de duplicados)."""

    def classify(self, incident_id: str, raw_text: str) -> TriageResult:
        ...


@runtime_checkable
class DuplicateDetectorPort(Protocol):
    """Decide si un incidente nuevo duplica a otros abiertos."""

    def detect_open_duplicates(
        self, incident_id: str, title: str, raw_text: str, duplicate_group_key: str
    ) -> DuplicateDetectionResult:
        ...
