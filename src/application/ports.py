"""Puertos secundarios: lo que la aplicación necesita de la infraestructura."""

from typing import List, Optional, Protocol, runtime_checkable

from src.domain.models import Incident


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
