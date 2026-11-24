"""Casos de uso de IncidentOps compartidos por todos los adaptadores primarios."""

from dataclasses import dataclass, field
from datetime import datetime
from typing import List, Optional

from src.application.ports import IncidentRepositoryPort
from src.domain.models import IncidentStatus, SeverityLevel, TriageResult
from src.domain.sla_calculator import evaluate_sla_status
from src.domain.triage_rules import classify_incident_report


class ValidationError(ValueError):
    """Entrada inválida para un caso de uso (vacía, solo espacios o fuera de rango)."""


@dataclass(frozen=True)
class ActiveIncidentView:
    """Incidente activo con su estado de SLA al instante de referencia."""

    incident_id: str
    title: str
    component: str
    severity: SeverityLevel
    status: IncidentStatus
    elapsed_minutes: int
    is_breached: bool
    requires_escalation: bool


@dataclass(frozen=True)
class ActiveIncidentsSummary:
    reference_time: datetime
    total_active: int
    breached_count: int
    incidents: List[ActiveIncidentView] = field(default_factory=list)


def _require_text(value: Optional[str], field_name: str) -> str:
    if value is None or not value.strip():
        raise ValidationError(f"El campo '{field_name}' no puede estar vacío.")
    return value.strip()


class IncidentService:
    """Punto de entrada único a la lógica de negocio para REST, CLI y futuros adaptadores."""

    def __init__(self, repository: Optional[IncidentRepositoryPort] = None) -> None:
        self._repository = repository

    @property
    def repository(self) -> IncidentRepositoryPort:
        if self._repository is None:
            raise RuntimeError("IncidentService necesita un repositorio para este caso de uso.")
        return self._repository

    def triage_incident(self, incident_id: str, raw_text: str) -> TriageResult:
        """Clasifica un reporte sin persistirlo (H001)."""
        return classify_incident_report(
            _require_text(incident_id, "incident_id"),
            _require_text(raw_text, "raw_text"),
        )

    def get_active_incidents_summary(
        self,
        component_filter: Optional[str] = None,
        reference_time: Optional[datetime] = None,
    ) -> ActiveIncidentsSummary:
        """Resumen de incidentes OPEN/IN_PROGRESS con su SLA (H002)."""
        reference = reference_time or datetime.now()
        component = component_filter.strip() if component_filter and component_filter.strip() else None

        views: List[ActiveIncidentView] = []
        for incident in self.repository.list_active_incidents(component):
            sla = evaluate_sla_status(incident, reference)
            views.append(
                ActiveIncidentView(
                    incident_id=incident.incident_id,
                    title=incident.title,
                    component=incident.component,
                    severity=incident.severity,
                    status=incident.status,
                    elapsed_minutes=sla.elapsed_minutes,
                    is_breached=sla.is_breached,
                    requires_escalation=sla.requires_escalation,
                )
            )
        return ActiveIncidentsSummary(
            reference_time=reference,
            total_active=len(views),
            breached_count=sum(1 for v in views if v.is_breached),
            incidents=views,
        )
