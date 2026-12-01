"""Casos de uso de IncidentOps compartidos por todos los adaptadores primarios."""

import sys
import uuid
from dataclasses import dataclass, field
from datetime import datetime
from typing import List, Optional, get_args

from src.application.ports import (
    DuplicateDetectorPort,
    IncidentRepositoryPort,
    IncidentSemanticSearchPort,
    TriageClassifierPort,
)
from src.domain.models import (
    Incident,
    IncidentStatus,
    SimilarIncidentMatch,
    SLAEvaluation,
    SeverityLevel,
    TriageResult,
)
from src.domain.sla_calculator import evaluate_sla_status, normalize_timestamp
from src.domain.triage_rules import classify_incident_report

VALID_STATUSES = get_args(IncidentStatus)


class ValidationError(ValueError):
    """Entrada inválida para un caso de uso (vacía, solo espacios o fuera de rango)."""


class IncidentNotFoundError(LookupError):
    """El incidente solicitado no existe."""

    def __init__(self, incident_id: str) -> None:
        super().__init__(f"No existe el incidente '{incident_id}'.")
        self.incident_id = incident_id


class SemanticSearchUnavailableError(RuntimeError):
    """No hay un índice semántico configurado (requiere PostgreSQL + GEMINI_API_KEY)."""


@dataclass(frozen=True)
class IncidentRegistration:
    """Resultado de registrar un incidente: entidad guardada, clasificación y duplicados."""

    incident: Incident
    triage: TriageResult
    is_duplicate: bool
    duplicate_of: List[str]
    duplicate_strategy: str = "exact_key"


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

    def __init__(
        self,
        repository: Optional[IncidentRepositoryPort] = None,
        semantic_store: Optional[IncidentSemanticSearchPort] = None,
        duplicate_detector: Optional[DuplicateDetectorPort] = None,
        triage_classifier: Optional[TriageClassifierPort] = None,
    ) -> None:
        self._repository = repository
        self._semantic_store = semantic_store
        self._duplicate_detector = duplicate_detector
        self._triage_classifier = triage_classifier

    def _classify(self, incident_id: str, raw_text: str) -> TriageResult:
        """Clasificador inyectado (H005) o, si no hay, las reglas del dominio."""
        if self._triage_classifier is None:
            return classify_incident_report(incident_id, raw_text)
        return self._triage_classifier.classify(incident_id, raw_text)

    @property
    def repository(self) -> IncidentRepositoryPort:
        if self._repository is None:
            raise RuntimeError("IncidentService necesita un repositorio para este caso de uso.")
        return self._repository

    def triage_incident(self, incident_id: str, raw_text: str) -> TriageResult:
        """Clasifica un reporte sin persistirlo (H001; con agente desde H005)."""
        return self._classify(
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
            try:
                sla = evaluate_sla_status(incident, reference)
            except ValueError as exc:
                raise ValidationError(f"{incident.incident_id}: {exc}") from exc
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

    def create_incident(
        self,
        title: str,
        raw_text: str,
        incident_id: Optional[str] = None,
        created_at: Optional[datetime] = None,
        status: Optional[str] = None,
    ) -> IncidentRegistration:
        """Clasifica, detecta duplicados abiertos y guarda el incidente (H003)."""
        title = _require_text(title, "title")
        raw_text = _require_text(raw_text, "raw_text")
        incident_id = (incident_id or "").strip() or f"INC-{uuid.uuid4().hex[:8].upper()}"
        status = (status or "OPEN").strip().upper()
        if status not in VALID_STATUSES:
            raise ValidationError(
                f"Estado no válido: '{status}'. Use uno de {', '.join(VALID_STATUSES)}."
            )
        created = normalize_timestamp(created_at or datetime.now())

        triage = self._classify(incident_id, raw_text)
        if self._duplicate_detector is not None:
            detection = self._duplicate_detector.detect_open_duplicates(
                incident_id, title, raw_text, triage.duplicate_group_key
            )
            duplicate_ids, duplicate_strategy = list(detection.duplicate_of), detection.strategy
        else:
            duplicates = self.repository.find_open_duplicates(
                triage.duplicate_group_key, exclude_incident_id=incident_id
            )
            duplicate_ids, duplicate_strategy = [d.incident_id for d in duplicates], "exact_key"
        incident = Incident(
            incident_id=incident_id,
            title=title,
            component=triage.component,
            severity=triage.severity,
            status=status,  # type: ignore[arg-type]  (validado contra VALID_STATUSES)
            created_at=created,
            resolved_at=created if status == "RESOLVED" else None,
            recommended_team=triage.recommended_team,
            duplicate_group_key=triage.duplicate_group_key,
        )
        self.repository.save_incident(incident)
        self._index(incident, raw_text)
        return IncidentRegistration(
            incident=incident,
            triage=triage,
            is_duplicate=bool(duplicate_ids),
            duplicate_of=duplicate_ids,
            duplicate_strategy=duplicate_strategy,
        )

    def _index(self, incident: Incident, raw_text: str) -> None:
        """Indexa en el almacén semántico; un fallo (cuota, red) no aborta el registro."""
        if self._semantic_store is None:
            return
        try:
            self._semantic_store.index_incident(
                incident.incident_id, incident.title, raw_text, incident.component, incident.status
            )
        except Exception as exc:  # noqa: BLE001
            print(
                f"[incidentops] aviso: no se indexó {incident.incident_id} en el almacén "
                f"semántico: {exc}",
                file=sys.stderr,
            )

    def search_similar_incidents(
        self, query: str, limit: int = 5, only_open: bool = True
    ) -> List[SimilarIncidentMatch]:
        """Busca incidentes parecidos por similitud coseno en el índice semántico."""
        query = _require_text(query, "query")
        if limit <= 0:
            raise ValidationError("'limit' debe ser mayor que 0.")
        if self._semantic_store is None:
            raise SemanticSearchUnavailableError(
                "La búsqueda semántica requiere DATABASE_URL de PostgreSQL con pgvector y "
                "GEMINI_API_KEY."
            )
        return self._semantic_store.search_similar(query, limit=limit, only_open=only_open)

    def evaluate_incident_sla(
        self, incident_id: str, reference_time: Optional[datetime] = None
    ) -> SLAEvaluation:
        """Audita el SLA de un incidente guardado en un instante de referencia (H003)."""
        incident_id = _require_text(incident_id, "incident_id")
        incident = self.repository.get_incident(incident_id)
        if incident is None:
            raise IncidentNotFoundError(incident_id)
        try:
            return evaluate_sla_status(incident, reference_time or datetime.now())
        except ValueError as exc:
            raise ValidationError(str(exc)) from exc

    def check_health(self) -> bool:
        """True si la persistencia configurada responde a una consulta real (H004)."""
        try:
            return bool(self.repository.check_health())
        except Exception:  # noqa: BLE001 - un chequeo de salud nunca debe tumbar el proceso
            return False
