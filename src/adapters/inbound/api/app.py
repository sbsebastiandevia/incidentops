"""Adaptador REST: traduce HTTP <-> IncidentService."""

import os
from dataclasses import asdict
from datetime import datetime
from typing import Optional

from fastapi import FastAPI, HTTPException, Query

from src.adapters.inbound.api.schemas import (
    ActiveIncidentItem,
    ActiveIncidentsSummaryResponse,
    TriageRequest,
    TriageResponse,
)
from src.adapters.outbound.factory import create_repository
from src.application.services import IncidentService, ValidationError


def build_service() -> IncidentService:
    """Arma el servicio con el repositorio indicado por DATABASE_URL."""
    return IncidentService(create_repository(os.environ.get("DATABASE_URL")))


def create_app(service: Optional[IncidentService] = None) -> FastAPI:
    service = service or build_service()
    app = FastAPI(title="IncidentOps API", version="0.2.0")

    @app.post("/api/v1/incidents/triage", response_model=TriageResponse)
    def triage(request: TriageRequest) -> TriageResponse:
        try:
            result = service.triage_incident(request.incident_id, request.raw_text)
        except ValidationError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        return TriageResponse(**asdict(result))

    @app.get("/api/v1/incidents/summary", response_model=ActiveIncidentsSummaryResponse)
    def active_summary(
        component: Optional[str] = Query(default=None),
        reference_time: Optional[datetime] = Query(default=None),
    ) -> ActiveIncidentsSummaryResponse:
        summary = service.get_active_incidents_summary(component, reference_time)
        return ActiveIncidentsSummaryResponse(
            reference_time=summary.reference_time,
            total_active=summary.total_active,
            breached_count=summary.breached_count,
            incidents=[ActiveIncidentItem(**asdict(item)) for item in summary.incidents],
        )

    return app


app = create_app()
