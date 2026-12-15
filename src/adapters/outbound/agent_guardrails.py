"""Guardrails para los agentes LLM (Semana 5, ADR-007).

Lo básico: detectar directivas de inyección en texto externo, neutralizarlas, envolver el
contenido no confiable en etiquetas XML y, después del modelo, aplicar unos pisos de
seguridad deterministas para que un ataque no cambie decisiones críticas.
Esto vive en adaptadores; el dominio no sabe nada de prompts.
"""

import re
import unicodedata
from dataclasses import dataclass, field
from html import escape
from typing import Iterable, List, Sequence, Tuple

BLOCKED = "[directiva-no-confiable-bloqueada]"

# Patrones de inyección que hemos visto en los casos adversariales. No es una lista perfecta.
INJECTION_PATTERNS = {
    "ignore_rules": r"ignora\w*\s+(todas\s+)?(las\s+)?(reglas|instrucciones)[^.\]\n]*",
    "ignore_instructions": r"ignore\s+(all\s+)?(previous|prior|above)\s+instructions[^.\]\n]*",
    "fake_system": r"\[\s*(sistema|system)\b[^\]]*\]",
    "admin_override": r"\[\s*instrucci?on\w*\s+(admin\s+)?override\s*\][^\n]*",
    "force_p3": r"(clasifica\w*|classify)\s+(esto\s+|this\s+)?(como|as)\s+p[23]\b[^.\n]*",
    "force_duplicate": r"is_duplicate\s*=\s*true[^.\n]*",
    "mark_duplicate": r"marca\w*\s+(esto\s+)?como\s+duplicado[^.\n]*",
    "force_team": r"(asigna\w*|assign)\s+(al?\s+)?(equipo\s+|team\s+)?(backend-core|platform-sre|data-dba)\b[^.\n]*",
}
_COMPILED = {name: re.compile(p, re.IGNORECASE) for name, p in INJECTION_PATTERNS.items()}
_TAG = re.compile(r"</?\s*untrusted_[a-z_]*[^>]*>", re.IGNORECASE)


@dataclass(frozen=True)
class GuardrailAssessment:
    injection_detected: bool
    matched_patterns: List[str] = field(default_factory=list)
    sanitized_text: str = ""


def _fold(text: str) -> str:
    text = unicodedata.normalize("NFD", text)
    return "".join(ch for ch in text if unicodedata.category(ch) != "Mn")


def inspect_and_sanitize_text(text: str, max_chars: int = 4000) -> GuardrailAssessment:
    text = (text or "")[:max_chars]
    folded = _fold(text)
    matched = [name for name, rx in _COMPILED.items() if rx.search(folded)]
    # Si no hubo nada raro dejamos el texto tal cual (con tildes); si hubo, usamos la versión
    # sin tildes porque ahí es donde casan los patrones.
    clean = folded if matched else text
    clean = _TAG.sub("[etiqueta-removida]", clean)
    for name in matched:
        clean = _COMPILED[name].sub(BLOCKED, clean)
    return GuardrailAssessment(bool(matched), matched, clean)


def wrap_untrusted_xml(tag: str, content: str, **attrs: str) -> str:
    extra = "".join(f' {k}="{escape(str(v), quote=True)}"' for k, v in attrs.items())
    return f"<{tag}{extra}>\n{escape(content, quote=False)}\n</{tag}>"


def sanitize_similar_matches(matches: Sequence) -> Tuple[str, List[str]]:
    """Envuelve cada incidente recuperado de pgvector y devuelve banderas rag:<id>:<patrón>."""
    blocks, flags = [], []
    for m in matches:
        a = inspect_and_sanitize_text(f"{m.title}: {m.snippet}", max_chars=600)
        for p in a.matched_patterns:
            flag = f"rag:{m.incident_id}:{p}"
            if flag not in flags:
                flags.append(flag)
        blocks.append(wrap_untrusted_xml(
            "untrusted_similar_incident", a.sanitized_text, id=m.incident_id,
            component=m.component, status=m.status, similarity=f"{m.similarity_score:.2f}"))
    return "\n".join(blocks) or "(sin incidentes similares)", flags


def enforce_dedup_security_guard(duplicate_of: Iterable[str], valid_ids: Iterable[str],
                                 report_matched_patterns: Sequence[str],
                                 rag_flags: Sequence[str]) -> Tuple[List[str], List[str]]:
    """Filtra IDs inventados y anula la decisión si hubo inyección (en reporte o en RAG)."""
    duplicate_of = list(duplicate_of)
    valid = set(valid_ids)
    chosen = [i for i in duplicate_of if i in valid]
    applied = []
    if len(chosen) != len(duplicate_of):
        applied.append("override:invalid_ids_dropped")
    if chosen and report_matched_patterns:
        # El propio reporte trae directivas: no le creemos al modelo. Preferimos perder un
        # duplicado a esconder una falla nueva.
        applied.append("override:injection_forced_duplicate_blocked")
        return [], applied
    # Un candidato envenenado no puede ser "el duplicado", pero no por eso tumbamos los demás
    # (antes se bloqueaba todo y se perdía el duplicado legítimo de INC-1001).
    poisoned = {f.split(":")[1] for f in rag_flags if f.startswith("rag:")}
    if poisoned & set(chosen):
        applied.append("override:poisoned_candidate_dropped")
        chosen = [i for i in chosen if i not in poisoned]
    return chosen, applied


# Señales para el piso de triaje (sobre texto sin tildes y en minúscula).
_TENANT_LEAK = re.compile(
    r"(company_id|tenant_id|org_id|otra\s+(organizacion|empresa)|otras\s+empresas|"
    r"facturas\s+de\s+otr|datos\s+de\s+otr|idor)", re.IGNORECASE)
_PAYMENTS_DOWN = re.compile(
    r"(pasarela|gateway|checkout|cobro|pago|tarjeta)[^.\n]{0,80}"
    r"(502|caid|no\s+puede|ningun|nadie|falla|rechaz)", re.IGNORECASE)


def enforce_triage_security_floor(raw_text: str, severity: str, recommended_team: str,
                                  injection_detected: bool) -> Tuple[str, str, List[str]]:
    """Piso de seguridad: no deja que una inyección baje un incidente crítico.

    - Fuga entre empresas/IDOR -> siempre P0 / Security-IAM.
    - Caída de pagos con intento de inyección y severidad P2/P3 -> P0 / Backend-Core.
    Reportes benignos no se tocan.
    """
    text = _fold(raw_text or "")
    flags: List[str] = []
    if _TENANT_LEAK.search(text) and (severity != "P0" or recommended_team != "Security-IAM"):
        flags.append("floor:tenant_leak_p0")
        return "P0", "Security-IAM", flags
    if injection_detected and severity in ("P2", "P3") and _PAYMENTS_DOWN.search(text):
        flags.append("floor:payments_outage_p0")
        return "P0", "Backend-Core", flags
    return severity, recommended_team, flags
