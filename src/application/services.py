"""Casos de uso de IncidentOps compartidos por todos los adaptadores primarios."""

from src.domain.models import TriageResult
from src.domain.triage_rules import classify_incident_report


class ValidationError(ValueError):
    """Entrada inválida para un caso de uso (vacía o solo espacios)."""


def _require_text(value: str, field: str) -> str:
    if value is None or not value.strip():
        raise ValidationError(f"El campo '{field}' no puede estar vacío.")
    return value.strip()


class IncidentService:
    """Punto de entrada único a la lógica de negocio para REST, CLI y futuros adaptadores."""

    def triage_incident(self, incident_id: str, raw_text: str) -> TriageResult:
        """Clasifica un reporte sin persistirlo (H001)."""
        return classify_incident_report(
            _require_text(incident_id, "incident_id"),
            _require_text(raw_text, "raw_text"),
        )
