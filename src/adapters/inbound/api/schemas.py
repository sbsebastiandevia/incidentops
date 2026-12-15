"""Esquemas de transporte HTTP (Pydantic v2). No contienen reglas de negocio."""

from datetime import datetime
from typing import List, Optional

from pydantic import BaseModel, Field, field_validator

# Límites de entrada (Semana 5, V4): evita payloads gigantes hacia el agente y la BD.
MAX_INCIDENT_ID = 64
MAX_TITLE = 200
MAX_RAW_TEXT = 4000


def _not_blank(value: str) -> str:
    if not value.strip():
        raise ValueError("no puede estar vacío ni contener solo espacios")
    return value


class TriageRequest(BaseModel):
    incident_id: str = Field(max_length=MAX_INCIDENT_ID)
    raw_text: str = Field(max_length=MAX_RAW_TEXT)

    @field_validator("incident_id", "raw_text")
    @classmethod
    def not_blank(cls, value: str) -> str:
        return _not_blank(value)


class TriageResponse(BaseModel):
    incident_id: str
    severity: str
    component: str
    rationale: str
    recommended_team: str
    duplicate_group_key: str
    consistency_ratio: float
    strategy: str = "heuristic"
    similar_incident_ids: List[str] = Field(default_factory=list)


class ActiveIncidentItem(BaseModel):
    incident_id: str
    title: str
    component: str
    severity: str
    status: str
    elapsed_minutes: int
    is_breached: bool
    requires_escalation: bool


class ActiveIncidentsSummaryResponse(BaseModel):
    reference_time: datetime
    total_active: int
    breached_count: int
    incidents: List[ActiveIncidentItem]


class CreateIncidentRequest(BaseModel):
    title: str = Field(max_length=MAX_TITLE)
    raw_text: str = Field(max_length=MAX_RAW_TEXT)
    incident_id: Optional[str] = Field(default=None, max_length=MAX_INCIDENT_ID)
    created_at: Optional[datetime] = None
    status: Optional[str] = None

    @field_validator("title", "raw_text")
    @classmethod
    def not_blank(cls, value: str) -> str:
        return _not_blank(value)


class IncidentCreatedResponse(BaseModel):
    incident_id: str
    title: str
    status: str
    created_at: datetime
    severity: str
    component: str
    recommended_team: str
    duplicate_group_key: str
    rationale: str
    is_duplicate: bool
    duplicate_of: List[str]
    duplicate_strategy: str = "exact_key"
    triage_strategy: str = "heuristic"
    similar_incident_ids: List[str] = Field(default_factory=list)


class SLAEvaluationResponse(BaseModel):
    incident_id: str
    severity: str
    elapsed_minutes: int
    allowed_minutes: int
    remaining_minutes: int
    is_breached: bool
    requires_escalation: bool


class HealthResponse(BaseModel):
    status: str
    database: str
