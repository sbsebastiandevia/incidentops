"""Entidades de dominio y tipos de datos para IncidentOps."""

from dataclasses import dataclass
from datetime import datetime
from typing import List, Literal, Optional, Tuple

SeverityLevel = Literal["P0", "P1", "P2", "P3"]
IncidentStatus = Literal["OPEN", "IN_PROGRESS", "ESCALATION_REQUIRED", "RESOLVED"]
TeamName = Literal["Backend-Core", "Platform-SRE", "Data-DBA", "Security-IAM"]


@dataclass(frozen=True)
class SLARule:
    """Define el acuerdo de nivel de servicio (SLA) para un nivel de severidad."""

    severity: SeverityLevel
    max_resolution_minutes: int
    operates_24x7: bool
    escalation_threshold_ratio: float = 0.75


@dataclass
class Incident:
    """Representa un incidente registrado en la plataforma IncidentOps."""

    incident_id: str
    title: str
    component: str
    severity: SeverityLevel
    status: IncidentStatus
    created_at: datetime
    resolved_at: Optional[datetime] = None
    recommended_team: Optional[TeamName] = None
    duplicate_group_key: Optional[str] = None


@dataclass(frozen=True)
class SLAEvaluation:
    """Resultado determinista de la evaluación de SLA de un incidente."""

    incident_id: str
    severity: SeverityLevel
    elapsed_minutes: int
    allowed_minutes: int
    remaining_minutes: int
    is_breached: bool
    requires_escalation: bool


@dataclass(frozen=True)
class TriageResult:
    """Resultado estructurado producido por el motor de triaje."""

    incident_id: str
    severity: SeverityLevel
    component: str
    rationale: str
    recommended_team: TeamName = "Backend-Core"
    duplicate_group_key: str = ""
    consistency_ratio: float = 1.0
    # H005: quién clasificó ("heuristic", "langgraph_agent", "heuristic_fallback") y qué
    # incidentes históricos similares se usaron como referencia (máximo 3).
    strategy: str = "heuristic"
    similar_incident_ids: Tuple[str, ...] = ()


@dataclass(frozen=True)
class SimilarIncidentMatch:
    """Incidente histórico recuperado por similitud semántica."""

    incident_id: str
    title: str
    component: str
    status: IncidentStatus
    similarity_score: float
    snippet: str


@dataclass(frozen=True)
class DuplicateDetectionResult:
    """Decisión sobre si un incidente nuevo duplica a otros abiertos."""

    is_duplicate: bool
    duplicate_of: List[str]
    strategy: str
    rationale: str
    candidate_ids: List[str]
