"""Adaptador PostgreSQL (psycopg 3, sin ORM) para IncidentRepositoryPort (ADR-004).

- Una conexión corta por operación: si el contenedor `db` se reinicia, la siguiente
  operación vuelve a conectar sin reiniciar la API.
- El esquema se crea de forma perezosa en la primera operación de datos: construir el
  repositorio no se conecta, así el chequeo de salud puede responder 503 en vez de
  impedir el arranque.
- Fechas como TEXT ISO 8601, igual que en SQLite, para que el dominio reciba los mismos valores.
"""

from contextlib import contextmanager
from datetime import datetime
from typing import Any, Dict, Iterator, List, Optional

import psycopg
from psycopg.rows import dict_row

from src.domain.models import Incident
from src.domain.sla_calculator import SLA_POLICY_TABLE

ACTIVE_STATUSES = ("OPEN", "IN_PROGRESS")
OPEN_STATUSES = ("OPEN", "IN_PROGRESS", "ESCALATION_REQUIRED")

_SCHEMA = (
    """
    CREATE TABLE IF NOT EXISTS sla_policies (
        severity TEXT PRIMARY KEY,
        max_resolution_minutes INTEGER NOT NULL,
        operates_24x7 BOOLEAN NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS incidents (
        incident_id TEXT PRIMARY KEY,
        title TEXT NOT NULL,
        component TEXT NOT NULL,
        severity TEXT NOT NULL,
        status TEXT NOT NULL,
        created_at TEXT NOT NULL,
        resolved_at TEXT,
        recommended_team TEXT,
        duplicate_group_key TEXT
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_incidents_component_status ON incidents (component, status)",
    "CREATE INDEX IF NOT EXISTS idx_incidents_dup_key ON incidents (duplicate_group_key, status)",
)


class PostgresIncidentRepository:
    """Persistencia de incidentes en PostgreSQL."""

    def __init__(self, database_url: str, connect_timeout: int = 3) -> None:
        self._database_url = database_url
        self._connect_timeout = connect_timeout
        self._schema_ready = False

    @contextmanager
    def _connect(self) -> Iterator[psycopg.Connection]:
        with psycopg.connect(
            self._database_url, row_factory=dict_row, connect_timeout=self._connect_timeout
        ) as conn:
            yield conn

    @contextmanager
    def _session(self) -> Iterator[psycopg.Connection]:
        with self._connect() as conn:
            if not self._schema_ready:
                self._create_schema(conn)
                self._schema_ready = True
            yield conn

    @staticmethod
    def _create_schema(conn: psycopg.Connection) -> None:
        for statement in _SCHEMA:
            conn.execute(statement)
        with conn.cursor() as cur:
            cur.executemany(
                """
                INSERT INTO sla_policies (severity, max_resolution_minutes, operates_24x7)
                VALUES (%s, %s, %s)
                ON CONFLICT (severity) DO UPDATE SET
                    max_resolution_minutes = EXCLUDED.max_resolution_minutes,
                    operates_24x7 = EXCLUDED.operates_24x7
                """,
                [
                    (r.severity, r.max_resolution_minutes, r.operates_24x7)
                    for r in SLA_POLICY_TABLE.values()
                ],
            )

    @staticmethod
    def _to_incident(row: Dict[str, Any]) -> Incident:
        return Incident(
            incident_id=row["incident_id"],
            title=row["title"],
            component=row["component"],
            severity=row["severity"],
            status=row["status"],
            created_at=datetime.fromisoformat(row["created_at"]),
            resolved_at=datetime.fromisoformat(row["resolved_at"]) if row["resolved_at"] else None,
            recommended_team=row["recommended_team"],
            duplicate_group_key=row["duplicate_group_key"],
        )

    def save_incident(self, incident: Incident) -> None:
        with self._session() as conn:
            conn.execute(
                """
                INSERT INTO incidents
                    (incident_id, title, component, severity, status, created_at, resolved_at,
                     recommended_team, duplicate_group_key)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
                ON CONFLICT (incident_id) DO UPDATE SET
                    title = EXCLUDED.title,
                    component = EXCLUDED.component,
                    severity = EXCLUDED.severity,
                    status = EXCLUDED.status,
                    created_at = EXCLUDED.created_at,
                    resolved_at = EXCLUDED.resolved_at,
                    recommended_team = EXCLUDED.recommended_team,
                    duplicate_group_key = EXCLUDED.duplicate_group_key
                """,
                (
                    incident.incident_id,
                    incident.title,
                    incident.component,
                    incident.severity,
                    incident.status,
                    incident.created_at.isoformat(),
                    incident.resolved_at.isoformat() if incident.resolved_at else None,
                    incident.recommended_team,
                    incident.duplicate_group_key,
                ),
            )

    def get_incident(self, incident_id: str) -> Optional[Incident]:
        with self._session() as conn:
            row = conn.execute(
                "SELECT * FROM incidents WHERE incident_id = %s", (incident_id,)
            ).fetchone()
        return self._to_incident(row) if row else None

    def find_open_duplicates(
        self, duplicate_group_key: str, exclude_incident_id: str
    ) -> List[Incident]:
        with self._session() as conn:
            rows = conn.execute(
                "SELECT * FROM incidents "
                "WHERE duplicate_group_key = %s AND status = ANY(%s) AND incident_id <> %s "
                "ORDER BY created_at, incident_id",
                (duplicate_group_key, list(OPEN_STATUSES), exclude_incident_id),
            ).fetchall()
        return [self._to_incident(row) for row in rows]

    def list_active_incidents(self, component: Optional[str] = None) -> List[Incident]:
        sql = (
            "SELECT i.* FROM incidents i "
            "INNER JOIN sla_policies p ON p.severity = i.severity "
            "WHERE i.status = ANY(%s)"
        )
        params: List[Any] = [list(ACTIVE_STATUSES)]
        if component:
            sql += " AND i.component = %s"
            params.append(component)
        sql += " ORDER BY i.created_at, i.incident_id"
        with self._session() as conn:
            rows = conn.execute(sql, params).fetchall()
        return [self._to_incident(row) for row in rows]

    def check_health(self) -> bool:
        try:
            with self._connect() as conn:
                row = conn.execute("SELECT 1 AS ok").fetchone()
            return row is not None and row["ok"] == 1
        except psycopg.Error:
            return False
