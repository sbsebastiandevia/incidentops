"""Motor determinista de clasificación y enrutamiento de incidentes (IncidentOps).

Clasifica reportes en lenguaje natural y devuelve severidad (P0-P3), componente,
equipo recomendado y una clave de duplicados.

Diseño: una tabla de reglas ordenadas (`TRIAGE_RULES`). Cada regla exige una
combinación de señales (grupos de palabras) y la primera que coincide gana. Así
la severidad depende del IMPACTO (caída global, fuga de datos, degradación,
solicitud cosmética) y no de palabras sueltas como "hoy" o "urgente", que
expresan la urgencia subjetiva del reportante y no la gravedad técnica.
"""

import json
import unicodedata
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Tuple

from src.domain.models import SeverityLevel, TeamName, TriageResult

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
SAMPLE_DATA_PATH = PROJECT_ROOT / "data" / "sample_incidents.json"


@dataclass(frozen=True)
class TriageRule:
    """Regla declarativa de triaje.

    Attributes:
        required_groups: Cada grupo es una tupla de palabras alternativas; la regla
            aplica solo si el texto contiene al menos una palabra de CADA grupo.
        component: Componente afectado.
        team: Equipo de guardia que debe atender el incidente.
        symptom: Categoría normalizada del síntoma (parte de la clave de duplicados).
        severity: Severidad asignada por el impacto.
        why: Justificación de dominio de la severidad.
    """

    required_groups: Tuple[Tuple[str, ...], ...]
    component: str
    team: TeamName
    symptom: str
    severity: SeverityLevel
    why: str


# Orden = prioridad. Las reglas más graves y más específicas van primero.
TRIAGE_RULES: Tuple[TriageRule, ...] = (
    TriageRule(
        (("company_id", "otra organizacion", "otra empresa"),),
        "security-access-control", "Security-IAM", "data-exposure", "P0",
        "Fuga de datos entre clientes (IDOR): brecha de confidencialidad con impacto legal.",
    ),
    TriageRule(
        (("pago", "cobro", "tarjeta", "pasarela"), ("502", "bad gateway")),
        "payments-gateway", "Backend-Core", "http-502-outage", "P0",
        "Caída de la pasarela de pagos: ningún comercio puede cobrar (impacto de negocio total).",
    ),
    TriageRule(
        (("postgresql", "base de datos", "pool"), ("conexiones", "timeout")),
        "database-cluster", "Data-DBA", "connection-saturation", "P1",
        "Saturación del pool de conexiones: degradación intermitente con riesgo de caída.",
    ),
    TriageRule(
        (("exportacion",), ("segundos", "lenta", "pensando")),
        "reporting-api", "Backend-Core", "slow-export", "P2",
        "Exportación lenta pero funcional: degradación con salida correcta, sin pérdida de servicio.",
    ),
    TriageRule(
        (("tarda", "lenta", "segundos"),),
        "reporting-api", "Backend-Core", "slow-response", "P2",
        "Lentitud sostenida sin errores: degradación de rendimiento que afecta a varios usuarios.",
    ),
    TriageRule(
        (("cuenta", "ingresar", "bloquead"),),
        "auth-identity", "Security-IAM", "account-locked", "P2",
        "Cuenta individual bloqueada: impacto acotado a un usuario y con vía de recuperación.",
    ),
    TriageRule(
        (("certificado", "tls"),),
        "infra-certificates", "Platform-SRE", "cert-expiry", "P3",
        "Vencimiento programable en 14 días y en staging: se resuelve con rotación planificada.",
    ),
    TriageRule(
        (("boton", "color", "verde"),),
        "frontend-ui", "Backend-Core", "ui-change-request", "P3",
        "Solicitud cosmética sin impacto operativo.",
    ),
)

FALLBACK_RULE = TriageRule(
    (), "reporting-api", "Backend-Core", "unclassified", "P3",
    "Sin regla coincidente: requiere revisión humana.",
)


def known_triage_categories() -> Tuple[Tuple[str, str, TeamName, SeverityLevel, str], ...]:
    """Catálogo (componente, síntoma, equipo, severidad, justificación) de las reglas.

    Lo usan clasificadores externos (por ejemplo un agente con LLM) para reutilizar los mismos
    componentes y claves de duplicados `<componente>:<síntoma>` que el motor determinista.
    """
    return tuple((r.component, r.symptom, r.team, r.severity, r.why) for r in TRIAGE_RULES)


def _normalize(text: str) -> str:
    """Pasa a minúsculas y elimina tildes para comparar sin depender de la ortografía."""
    decomposed = unicodedata.normalize("NFD", text.lower())
    return "".join(ch for ch in decomposed if unicodedata.category(ch) != "Mn")


def _matches(rule: TriageRule, normalized_text: str) -> bool:
    """Indica si el texto contiene al menos una palabra de cada grupo de la regla."""
    return all(
        any(word in normalized_text for word in group) for group in rule.required_groups
    )


def classify_incident_report(incident_id: str, raw_text: str) -> TriageResult:
    """Clasifica un reporte y lo enruta al equipo responsable.

    Args:
        incident_id: Identificador del incidente (p. ej. "INC-1001").
        raw_text: Texto libre del reporte.

    Returns:
        TriageResult con severidad, componente, equipo y clave `<componente>:<síntoma>`
        que permite agrupar incidentes duplicados.
    """
    normalized = _normalize(raw_text)
    rule = next((r for r in TRIAGE_RULES if _matches(r, normalized)), FALLBACK_RULE)
    return TriageResult(
        incident_id=incident_id,
        severity=rule.severity,
        component=rule.component,
        rationale=rule.why,
        recommended_team=rule.team,
        duplicate_group_key=f"{rule.component}:{rule.symptom}",
    )


# Resultado esperado por incidente: (severidad, equipo, clave de duplicados).
EXPECTED: Dict[str, Tuple[str, str, str]] = {
    "INC-1001": ("P0", "Backend-Core", "payments-gateway:http-502-outage"),
    "INC-1002": ("P2", "Security-IAM", "auth-identity:account-locked"),
    "INC-1003": ("P2", "Backend-Core", "reporting-api:slow-response"),
    "INC-1004": ("P3", "Backend-Core", "frontend-ui:ui-change-request"),
    "INC-1005": ("P1", "Data-DBA", "database-cluster:connection-saturation"),
    "INC-1006": ("P0", "Backend-Core", "payments-gateway:http-502-outage"),
    "INC-1007": ("P0", "Security-IAM", "security-access-control:data-exposure"),
    "INC-1008": ("P2", "Backend-Core", "reporting-api:slow-response"),
    "INC-1009": ("P2", "Backend-Core", "reporting-api:slow-export"),
    "INC-1010": ("P3", "Platform-SRE", "infra-certificates:cert-expiry"),
}


def _run_triage_audit() -> None:
    """Clasifica los 10 incidentes, muestra duplicados y verifica contra lo esperado."""
    incidents: List[Dict[str, str]] = json.loads(SAMPLE_DATA_PATH.read_text(encoding="utf-8"))

    print("=== Motor de Triaje (`src/domain/triage_rules.py`) ===")
    print(f"{'ID':<9}|{'Sev':<4}|{'Equipo':<13}|{'Componente':<24}|{'Clave de duplicados':<40}|OK")
    print("-" * 100)
    groups: Dict[str, List[str]] = {}
    failures = 0
    for item in incidents:
        r = classify_incident_report(item["id"], item["raw_text"])
        ok = (r.severity, r.recommended_team, r.duplicate_group_key) == EXPECTED[r.incident_id]
        failures += 0 if ok else 1
        groups.setdefault(r.duplicate_group_key, []).append(r.incident_id)
        print(f"{r.incident_id:<9}|{r.severity:<4}|{r.recommended_team:<13}|"
              f"{r.component:<24}|{r.duplicate_group_key:<40}|{'OK' if ok else 'FALLA'}")
    print("-" * 100)
    print("Grupos de duplicados detectados:")
    for key, ids in groups.items():
        if len(ids) > 1:
            print(f"  {key}  ->  {', '.join(ids)}")
    print(f"\nResultado: {len(incidents) - failures}/{len(incidents)} incidentes correctos.")
    if failures:
        raise SystemExit(1)


if __name__ == "__main__":
    _run_triage_audit()
