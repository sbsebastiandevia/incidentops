"""Adaptador SQLite (`sqlite3` estándar) para IncidentRepositoryPort.

Extraído de `src/incident_repository.py` (Semana 1) eliminando el cuello de botella:
el listado de activos ya no trae toda la tabla ni consulta `sla_policies` por cada fila
(N+1); se resuelve en una sola consulta con INNER JOIN, filtro en SQL e índice
compuesto (component, status).
"""

import argparse
import sqlite3
import time
from datetime import datetime, timedelta
from typing import List, Optional

from src.domain.models import Incident, SeverityLevel
from src.domain.sla_calculator import SLA_POLICY_TABLE, evaluate_sla_status

ACTIVE_STATUSES = ("OPEN", "IN_PROGRESS")
OPEN_STATUSES = ("OPEN", "IN_PROGRESS", "ESCALATION_REQUIRED")
# Columnas agregadas en H003; se crean con ALTER TABLE si la base ya existía.
_H003_COLUMNS = {"recommended_team": "TEXT", "duplicate_group_key": "TEXT"}


class SQLiteIncidentRepository:
    """Persistencia de incidentes y políticas de SLA en SQLite."""

    def __init__(self, db_path: str = ":memory:") -> None:
        # FastAPI ejecuta rutas síncronas en un pool de hilos: la conexión se comparte.
        self.conn = sqlite3.connect(db_path, check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        self._init_schema()

    def _init_schema(self) -> None:
        cur = self.conn.cursor()
        cur.execute(
            """
            CREATE TABLE IF NOT EXISTS sla_policies (
                severity TEXT PRIMARY KEY,
                max_resolution_minutes INTEGER NOT NULL,
                operates_24x7 INTEGER NOT NULL
            )
            """
        )
        cur.execute(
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
            """
        )
        existing = {row["name"] for row in cur.execute("PRAGMA table_info(incidents)")}
        for column, sql_type in _H003_COLUMNS.items():
            if column not in existing:
                cur.execute(f"ALTER TABLE incidents ADD COLUMN {column} {sql_type}")
        cur.execute(
            "CREATE INDEX IF NOT EXISTS idx_incidents_component_status "
            "ON incidents(component, status)"
        )
        cur.execute(
            "CREATE INDEX IF NOT EXISTS idx_incidents_dup_key "
            "ON incidents(duplicate_group_key, status)"
        )
        cur.executemany(
            "INSERT OR REPLACE INTO sla_policies (severity, max_resolution_minutes, operates_24x7) "
            "VALUES (?, ?, ?)",
            [
                (r.severity, r.max_resolution_minutes, 1 if r.operates_24x7 else 0)
                for r in SLA_POLICY_TABLE.values()
            ],
        )
        self.conn.commit()

    @staticmethod
    def _to_incident(row: sqlite3.Row) -> Incident:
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
        self.conn.execute(
            """
            INSERT OR REPLACE INTO incidents
                (incident_id, title, component, severity, status, created_at, resolved_at,
                 recommended_team, duplicate_group_key)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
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
        self.conn.commit()

    def get_incident(self, incident_id: str) -> Optional[Incident]:
        row = self.conn.execute(
            "SELECT * FROM incidents WHERE incident_id = ?", (incident_id,)
        ).fetchone()
        return self._to_incident(row) if row else None

    def find_open_duplicates(
        self, duplicate_group_key: str, exclude_incident_id: str
    ) -> List[Incident]:
        rows = self.conn.execute(
            "SELECT * FROM incidents "
            "WHERE duplicate_group_key = ? AND status IN (?, ?, ?) AND incident_id <> ? "
            "ORDER BY created_at, incident_id",
            (duplicate_group_key, *OPEN_STATUSES, exclude_incident_id),
        ).fetchall()
        return [self._to_incident(row) for row in rows]

    def list_active_incidents(self, component: Optional[str] = None) -> List[Incident]:
        sql = (
            "SELECT i.* FROM incidents i "
            "INNER JOIN sla_policies p ON p.severity = i.severity "
            "WHERE i.status IN (?, ?)"
        )
        params: list = list(ACTIVE_STATUSES)
        if component:
            sql += " AND i.component = ?"
            params.append(component)
        sql += " ORDER BY i.created_at, i.incident_id"
        return [self._to_incident(row) for row in self.conn.execute(sql, params).fetchall()]

    def check_health(self) -> bool:
        try:
            return self.conn.execute("SELECT 1").fetchone()[0] == 1
        except sqlite3.Error:
            return False

    def seed_synthetic_incidents(self, total_records: int = 10000) -> None:
        """Puebla la base con registros sintéticos para el benchmark (mismo generador de la Semana 1)."""
        components = ["payments-gateway", "auth-identity", "database-cluster", "reporting-api", "frontend-ui"]
        severities: List[SeverityLevel] = ["P0", "P1", "P2", "P3"]
        statuses = ["RESOLVED", "RESOLVED", "RESOLVED", "OPEN", "IN_PROGRESS"]
        base_time = datetime(2026, 11, 1, 8, 0, 0)
        rows = []
        for idx in range(1, total_records + 1):
            status = statuses[(idx * 3 + idx // 5) % len(statuses)]
            comp = components[idx % len(components)]
            created = base_time + timedelta(minutes=((idx - 1) % 10000 + 1) * 2)
            resolved = (created + timedelta(minutes=45)).isoformat() if status == "RESOLVED" else None
            rows.append((
                f"INC-{idx:05d}", f"Reporte sintético #{idx} en {comp}", comp,
                severities[idx % len(severities)], status, created.isoformat(), resolved,
            ))
        self.conn.executemany(
            "INSERT OR REPLACE INTO incidents "
            "(incident_id, title, component, severity, status, created_at, resolved_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            rows,
        )
        self.conn.commit()


def _run_benchmark() -> None:
    parser = argparse.ArgumentParser(description="Benchmark del listado de activos en SQLite")
    parser.add_argument("--records", type=int, default=10000)
    parser.add_argument("--iterations", type=int, default=20)
    args = parser.parse_args()

    repo = SQLiteIncidentRepository()
    print(f"Sembrando {args.records} incidentes en SQLite en memoria...")
    repo.seed_synthetic_incidents(total_records=args.records)

    # Igual que en la Semana 1: listado + evaluación de SLA de cada fila, para comparar en igualdad.
    ref_time = datetime(2026, 11, 20, 12, 0, 0)
    start = time.perf_counter()
    found = 0
    for _ in range(args.iterations):
        active = repo.list_active_incidents(component="payments-gateway")
        found = len([evaluate_sla_status(incident, ref_time) for incident in active])
    elapsed_ms = (time.perf_counter() - start) * 1000

    print("=== Resultado del Benchmark (después de refactorizar) ===")
    print(f"Incidentes activos encontrados para 'payments-gateway': {found}")
    print(f"Tiempo total ({args.iterations} ejecuciones sobre {args.records} filas): {elapsed_ms:.2f} ms")
    print(f"Promedio por consulta: {elapsed_ms / args.iterations:.2f} ms")


if __name__ == "__main__":
    _run_benchmark()
