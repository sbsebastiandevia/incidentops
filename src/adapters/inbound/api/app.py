"""Adaptador REST: traduce HTTP <-> IncidentService."""

from dataclasses import asdict
from datetime import datetime
from typing import Optional

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import JSONResponse

from src.adapters.inbound.api.schemas import (
    ActiveIncidentItem,
    ActiveIncidentsSummaryResponse,
    CreateIncidentRequest,
    HealthResponse,
    IncidentCreatedResponse,
    SLAEvaluationResponse,
    TriageRequest,
    TriageResponse,
)
from src.adapters.outbound.factory import create_incident_service
from src.application.services import (
    IncidentNotFoundError,
    IncidentRegistration,
    IncidentService,
    ValidationError,
)


def build_service() -> IncidentService:
    """Arma el servicio desde el entorno (DATABASE_URL y, desde la Semana 3, GEMINI_*)."""
    return create_incident_service()


def _created_response(registration: IncidentRegistration) -> IncidentCreatedResponse:
    incident, triage = registration.incident, registration.triage
    return IncidentCreatedResponse(
        incident_id=incident.incident_id,
        title=incident.title,
        status=incident.status,
        created_at=incident.created_at,
        severity=triage.severity,
        component=triage.component,
        recommended_team=triage.recommended_team,
        duplicate_group_key=triage.duplicate_group_key,
        rationale=triage.rationale,
        is_duplicate=registration.is_duplicate,
        duplicate_of=registration.duplicate_of,
        duplicate_strategy=registration.duplicate_strategy,
        triage_strategy=triage.strategy,
        similar_incident_ids=list(triage.similar_incident_ids),
    )


def create_app(service: Optional[IncidentService] = None) -> FastAPI:
    service = service or build_service()
    app = FastAPI(title="IncidentOps API", version="0.4.0")

    @app.get(
        "/health",
        response_model=HealthResponse,
        responses={503: {"model": HealthResponse, "description": "Base de datos no disponible"}},
    )
    def health() -> JSONResponse:
        if service.check_health():
            body, code = HealthResponse(status="ok", database="connected"), 200
        else:
            body, code = HealthResponse(status="error", database="unavailable"), 503
        return JSONResponse(status_code=code, content=body.model_dump())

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
        try:
            summary = service.get_active_incidents_summary(component, reference_time)
        except ValidationError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        return ActiveIncidentsSummaryResponse(
            reference_time=summary.reference_time,
            total_active=summary.total_active,
            breached_count=summary.breached_count,
            incidents=[ActiveIncidentItem(**asdict(item)) for item in summary.incidents],
        )

    @app.post("/api/v1/incidents", response_model=IncidentCreatedResponse, status_code=201)
    def create_incident(request: CreateIncidentRequest) -> IncidentCreatedResponse:
        try:
            registration = service.create_incident(
                title=request.title,
                raw_text=request.raw_text,
                incident_id=request.incident_id,
                created_at=request.created_at,
                status=request.status,
            )
        except ValidationError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        return _created_response(registration)

    @app.get("/api/v1/incidents/{incident_id}/sla", response_model=SLAEvaluationResponse)
    def incident_sla(
        incident_id: str, reference_time: Optional[datetime] = Query(default=None)
    ) -> SLAEvaluationResponse:
        try:
            evaluation = service.evaluate_incident_sla(incident_id, reference_time)
        except IncidentNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except ValidationError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        return SLAEvaluationResponse(**asdict(evaluation))

    return app


app = create_app()
