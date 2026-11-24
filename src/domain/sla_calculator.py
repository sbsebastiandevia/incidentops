"""Módulo determinista para el cálculo y evaluación de acuerdos de nivel de servicio (SLA).

- P0 y P1 (`operates_24x7=True`) cuentan minutos de calendario continuo.
- P2 y P3 (`operates_24x7=False`) solo cuentan minutos dentro del horario hábil:
  Lunes a Viernes, 08:00 a 18:00 (máximo 600 min por día; sábados y domingos no
  descuentan tiempo). Ver `docs/adr/002-calculo-sla-horario-habil.md`.
"""

from datetime import datetime, time, timedelta, timezone
from typing import Dict

from src.domain.models import Incident, SLAEvaluation, SLARule, SeverityLevel

BUSINESS_DAY_START = time(8, 0)
BUSINESS_DAY_END = time(18, 0)
LAST_BUSINESS_WEEKDAY = 4  # datetime.weekday(): lunes=0 ... viernes=4
# Hora del negocio: Colombia (UTC-5, sin horario de verano).
BUSINESS_TIMEZONE = timezone(timedelta(hours=-5), "America/Bogota")

SLA_POLICY_TABLE: Dict[SeverityLevel, SLARule] = {
    "P0": SLARule(severity="P0", max_resolution_minutes=60, operates_24x7=True),
    "P1": SLARule(severity="P1", max_resolution_minutes=240, operates_24x7=True),
    "P2": SLARule(severity="P2", max_resolution_minutes=480, operates_24x7=False),
    "P3": SLARule(severity="P3", max_resolution_minutes=1440, operates_24x7=False),
}


def get_sla_rule_for_severity(severity: SeverityLevel) -> SLARule:
    """Obtiene la regla de SLA aplicable a una severidad validada contra la tabla."""
    if severity not in SLA_POLICY_TABLE:
        raise ValueError(f"Severidad no válida: {severity}")
    return SLA_POLICY_TABLE[severity]


def normalize_timestamp(value: datetime) -> datetime:
    """Lleva una fecha a hora local del negocio sin zona horaria.

    Las fechas sin zona (naive) ya se consideran hora del negocio y se devuelven igual.
    Las fechas con zona (aware) se convierten a UTC-5 y se les quita `tzinfo`, para que
    nunca se comparen fechas naive con aware (TypeError) ni se cuente mal el horario hábil.
    """
    if value.tzinfo is None or value.tzinfo.utcoffset(value) is None:
        return value
    return value.astimezone(BUSINESS_TIMEZONE).replace(tzinfo=None)


def business_minutes_between(start: datetime, end: datetime) -> int:
    """Cuenta los minutos hábiles (L-V 08:00-18:00) entre dos marcas de tiempo.

    Recorre día a día (complejidad O(D), D = días entre `start` y `end`) y suma la
    intersección de [start, end] con la ventana hábil de cada día laborable. Los
    sábados, domingos y las horas fuera de ventana aportan 0. Asume fechas ingenuas
    (sin zona horaria) en la hora local del negocio.

    Args:
        start: Momento de creación del incidente.
        end: Momento de resolución o de evaluación.

    Returns:
        Minutos hábiles completos transcurridos (0 si `end` no es posterior a `start`).
    """
    if end <= start:
        return 0
    total_seconds = 0.0
    day = start.date()
    while day <= end.date():
        if day.weekday() <= LAST_BUSINESS_WEEKDAY:
            window_start = datetime.combine(day, BUSINESS_DAY_START)
            window_end = datetime.combine(day, BUSINESS_DAY_END)
            overlap = min(end, window_end) - max(start, window_start)
            if overlap > timedelta(0):
                total_seconds += overlap.total_seconds()
        day += timedelta(days=1)
    return int(total_seconds // 60)


def evaluate_sla_status(incident: Incident, reference_time: datetime) -> SLAEvaluation:
    """Evalúa si un incidente ha incumplido su SLA o requiere escalamiento preventivo.

    Args:
        incident: Entidad del incidente a evaluar.
        reference_time: Marca de tiempo actual o de cierre contra la cual medir.

    Returns:
        SLAEvaluation con los minutos transcurridos, restantes y banderas de estado.
        `requires_escalation` es True mientras el incidente siga sin resolver y haya
        consumido el umbral preventivo (75 %) o ya haya incumplido el SLA.
    """
    rule = get_sla_rule_for_severity(incident.severity)
    created_at = normalize_timestamp(incident.created_at)
    end_time = normalize_timestamp(incident.resolved_at or reference_time)

    if end_time < created_at:
        raise ValueError("El tiempo de referencia no puede ser anterior a la creación.")

    if rule.operates_24x7:
        elapsed_minutes = int((end_time - created_at).total_seconds() // 60)
    else:
        elapsed_minutes = business_minutes_between(created_at, end_time)

    remaining_minutes = rule.max_resolution_minutes - elapsed_minutes
    is_breached = elapsed_minutes > rule.max_resolution_minutes

    escalation_limit = int(rule.max_resolution_minutes * rule.escalation_threshold_ratio)
    is_unresolved = incident.status != "RESOLVED" and incident.resolved_at is None
    # Se mantiene activo tras vencer el SLA: un incumplimiento exige escalar, no apagar la alerta.
    requires_escalation = is_unresolved and elapsed_minutes >= escalation_limit

    return SLAEvaluation(
        incident_id=incident.incident_id,
        severity=incident.severity,
        elapsed_minutes=elapsed_minutes,
        allowed_minutes=rule.max_resolution_minutes,
        remaining_minutes=remaining_minutes,
        is_breached=is_breached,
        requires_escalation=requires_escalation,
    )


def _case(
    name: str,
    severity: SeverityLevel,
    created: datetime,
    reference: datetime,
    expected_minutes: int,
    expected_breached: bool,
    expected_escalation: bool,
    status: str = "OPEN",
    resolved_at: "datetime | None" = None,
) -> bool:
    """Evalúa un caso, lo imprime y devuelve True si coincide con lo esperado."""
    incident = Incident(
        incident_id="INC-T", title=name, component="reporting-api",
        severity=severity, status=status, created_at=created, resolved_at=resolved_at,  # type: ignore[arg-type]
    )
    ev = evaluate_sla_status(incident, reference)
    ok = (ev.elapsed_minutes, ev.is_breached, ev.requires_escalation) == (
        expected_minutes, expected_breached, expected_escalation)
    print(f"{name:<52}|{severity:<3}|{ev.elapsed_minutes:>5} (esp. {expected_minutes:>4})|"
          f"{str(ev.is_breached):<6}|{str(ev.requires_escalation):<6}|{'OK' if ok else 'FALLA'}")
    return ok


def _run_demo() -> None:
    """Verifica 9 casos borde del cálculo de SLA (fines de semana, fuera de horario, 24/7)."""
    fri_1700 = datetime(2026, 11, 6, 17, 0)
    mon = lambda h, m=0: datetime(2026, 11, 9, h, m)  # noqa: E731  (lunes 9-nov-2026)
    print("=== Verificación del Cálculo de SLA ===")
    print(f"{'Caso':<52}|{'Sev':<3}|{'Minutos':<16}|{'Incump':<6}|{'Escal.':<6}|OK")
    print("-" * 100)
    results = [
        _case("1. P2 viernes 17:00 -> lunes 09:00 (cruza fin de semana)", "P2", fri_1700, mon(9), 120, False, False),
        _case("2. P2 creado sábado 10:00 -> lunes 08:30", "P2", datetime(2026, 11, 7, 10), mon(8, 30), 30, False, False),
        _case("3. P2 creado viernes 18:30 (fuera de ventana) -> lunes 08:00", "P2", datetime(2026, 11, 6, 18, 30), mon(8), 0, False, False),
        _case("4. P3 cruza dos fines de semana (vie 6 -> lun 16, 10:00)", "P3", datetime(2026, 11, 6, 16), datetime(2026, 11, 16, 10), 3240, True, True),
        _case("5. P0 24/7 viernes 17:00 -> lunes 09:00 (calendario)", "P0", fri_1700, mon(9), 3840, True, True),
        _case("6. P2 al 75 % exacto (360 min): escala, sin incumplir", "P2", mon(8), mon(14), 360, False, True),
        _case("7. P2 a 359 min: aún no escala", "P2", mon(8), mon(13, 59), 359, False, False),
        _case("8. P2 vencido (600 > 480): sigue escalando", "P2", mon(8), datetime(2026, 11, 10, 8), 600, True, True),
        _case("9. P2 resuelto a los 100 min: no escala", "P2", mon(8), mon(17), 100, False, False,
              status="RESOLVED", resolved_at=mon(9, 40)),
    ]
    print("-" * 100)
    print(f"Resultado: {sum(results)}/{len(results)} casos correctos.")
    if not all(results):
        raise SystemExit(1)


if __name__ == "__main__":
    _run_demo()
