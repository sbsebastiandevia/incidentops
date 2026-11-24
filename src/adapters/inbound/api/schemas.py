"""Esquemas de transporte HTTP (Pydantic v2). No contienen reglas de negocio."""

from datetime import datetime
from typing import List

from pydantic import BaseModel, field_validator


class TriageRequest(BaseModel):
    incident_id: str
    raw_text: str

    @field_validator("incident_id", "raw_text")
    @classmethod
    def not_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("no puede estar vacío ni contener solo espacios")
        return value


class TriageResponse(BaseModel):
    incident_id: str
    severity: str
    component: str
    rationale: str
    recommended_team: str
    duplicate_group_key: str
    consistency_ratio: float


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
