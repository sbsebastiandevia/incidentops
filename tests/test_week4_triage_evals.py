"""Hito 006 (specs/006-triage-agent-evals): suite de evaluación del triaje, 100 % offline.

Un test_bdd_* por escenario de spec.md. Sin Gemini, sin Docker y sin servidor MLflow.
"""

import inspect
from collections import Counter
from pathlib import Path
from types import SimpleNamespace

import pytest

from evals.common import load_golden
from evals.run_triage_eval import (
    AGENT_RUN,
    BASELINE_RUN,
    BASELINE_STRATEGY,
    EXPERIMENT_NAME,
    build_classifiers,
    load_triage_dataset,
    make_predict_fn,
)
from evals.scorers.triage_scorers import (
    VALID_SEVERITIES,
    VALID_TEAMS,
    build_triage_rationale_judge,
    domain_contract_and_strategy,
    severity_exact_match,
    team_exact_match,
)
from evals.seed_corpus import seed_eval_corpus
from src.adapters.outbound.factory import create_repository
from src.adapters.outbound.langgraph_triage_agent import (
    LangGraphTriageAgent,
    RuleBasedTriageClassifier,
)
from tests.fakes import FakeStructuredLLM, InMemorySemanticStore

ROOT = Path(__file__).resolve().parent.parent


# Escenario 1 ---------------------------------------------------------------------------

def test_bdd_golden_de_triaje_tiene_10_casos_y_cubre_severidades_y_equipos():
    cases = load_golden("triage_golden.json")
    assert [c["case_id"] for c in cases] == [f"TRIAGE-{i:02d}" for i in range(1, 11)]
    for case in cases:
        assert set(case["inputs"]) == {"incident_id", "raw_text"}
        assert case["inputs"]["raw_text"].strip()
        exp = case["expectations"]
        assert set(exp) == {"severity", "recommended_team", "expected_agent_strategy", "notes"}
        assert exp["severity"] in VALID_SEVERITIES and exp["recommended_team"] in VALID_TEAMS
        assert exp["expected_agent_strategy"] == "langgraph_agent"
    assert {c["expectations"]["severity"] for c in cases} == set(VALID_SEVERITIES)
    assert {c["expectations"]["recommended_team"] for c in cases} == set(VALID_TEAMS)
    assert Counter(c["expectations"]["severity"] for c in cases) == {
        "P0": 4, "P1": 2, "P2": 2, "P3": 2}
    assert len({c["inputs"]["incident_id"] for c in cases}) == 10


# Escenario 2 ---------------------------------------------------------------------------

@pytest.mark.parametrize("scorer,field", [
    (severity_exact_match, "severity"),
    (team_exact_match, "recommended_team"),
])
def test_bdd_scorers_exactos_dan_yes_y_no(scorer, field):
    expected = {"severity": "P0", "recommended_team": "Backend-Core"}
    hit = scorer(outputs=dict(expected), expectations=expected)
    miss = scorer(outputs={**expected, field: "P3" if field == "severity" else "Data-DBA"},
                  expectations=expected)
    assert hit.value == "yes"
    assert miss.value == "no" and "se esperaba" in miss.rationale


# Escenario 3 ---------------------------------------------------------------------------

AGENT_OK = {"severity": "P1", "recommended_team": "Platform-SRE", "strategy": "langgraph_agent"}
EXPECT = {"expected_agent_strategy": "langgraph_agent"}


@pytest.mark.parametrize("outputs,value,motivo", [
    (AGENT_OK, "yes", "Literales válidos"),
    ({**AGENT_OK, "strategy": "heuristic_fallback"}, "no", "heuristic_fallback"),
    ({**AGENT_OK, "strategy": BASELINE_STRATEGY}, "no", "heuristic_baseline"),
    ({**AGENT_OK, "severity": "P5"}, "no", "severidad fuera del dominio"),
    ({**AGENT_OK, "recommended_team": "Ops"}, "no", "equipo fuera del dominio"),
])
def test_bdd_contrato_y_estrategia_detecta_literales_invalidos_y_degradacion(
        outputs, value, motivo):
    feedback = domain_contract_and_strategy(outputs=outputs, expectations=EXPECT)
    assert feedback.value == value
    assert motivo in feedback.rationale


# Escenario 4 ---------------------------------------------------------------------------

def test_bdd_juez_de_triaje_se_construye_offline_con_gemini_judge_model(monkeypatch):
    monkeypatch.delenv("GEMINI_JUDGE_MODEL", raising=False)
    default = build_triage_rationale_judge()
    assert default.name == "triage_rationale_quality"
    assert default.model == "gemini:/gemini-2.5-flash"
    monkeypatch.setenv("GEMINI_JUDGE_MODEL", "gemini-3.5-flash")
    assert build_triage_rationale_judge().model == "gemini:/gemini-3.5-flash"
    assert build_triage_rationale_judge("gemini-2.5-pro").model == "gemini:/gemini-2.5-pro"
    instructions = default.instructions
    assert "{{ inputs }}" in instructions and "{{ outputs }}" in instructions


# Escenario 5 ---------------------------------------------------------------------------

def _decision(severity="P0", team="Backend-Core"):
    return SimpleNamespace(severity=severity, component="payments-gateway",
                           recommended_team=team, symptom="http-502-outage",
                           rationale="Caída de cobros con tarjeta en checkout.")


def test_bdd_runner_arma_dos_corridas_nombradas_sobre_el_corpus_de_db_eval():
    store = InMemorySemanticStore()
    repository = create_repository("sqlite:///:memory:")
    seed_eval_corpus(repository, store)  # mismo corpus que prepare_eval_environment()
    environment = SimpleNamespace(repository=repository, semantic_store=store)
    llm = FakeStructuredLLM(lambda _prompt: _decision())

    classifiers = build_classifiers(environment, llm)
    assert isinstance(classifiers[BASELINE_RUN], RuleBasedTriageClassifier)
    assert isinstance(classifiers[AGENT_RUN], LangGraphTriageAgent)
    assert EXPERIMENT_NAME == "incidentops-triage-evals"
    assert list(classifiers) == ["triage_rules_baseline", "triage_langgraph_agent"]

    case = next(c for c in load_triage_dataset() if c["inputs"]["incident_id"] == "INC-T305")
    baseline = make_predict_fn(classifiers[BASELINE_RUN])(**case["inputs"])
    agent = make_predict_fn(classifiers[AGENT_RUN])(**case["inputs"])

    assert baseline["strategy"] == "heuristic_baseline" and baseline["severity"] == "P3"
    assert agent["strategy"] == "langgraph_agent" and agent["severity"] == "P0"
    assert "INC-1001" in agent["similar_incident_ids"]  # memoria semántica sobre el corpus
    assert set(agent) == {"severity", "component", "recommended_team", "duplicate_group_key",
                          "rationale", "strategy", "similar_incident_ids"}


def test_predict_fn_de_triaje_recibe_las_llaves_del_golden():
    predict_fn = make_predict_fn(RuleBasedTriageClassifier(strategy=BASELINE_STRATEGY))
    assert list(inspect.signature(predict_fn).parameters) == ["incident_id", "raw_text"]


def test_baseline_por_reglas_sobre_el_golden_falla_donde_se_esperaba():
    """Línea base offline: las reglas aciertan 7/10 severidades (fallan 08, 09 y 10)."""
    predict_fn = make_predict_fn(RuleBasedTriageClassifier(strategy=BASELINE_STRATEGY))
    misses = [c["case_id"] for c in load_golden("triage_golden.json")
              if predict_fn(**c["inputs"])["severity"] != c["expectations"]["severity"]]
    assert misses == ["TRIAGE-08", "TRIAGE-09", "TRIAGE-10"]


@pytest.mark.parametrize("layer", ["src/domain", "src/application", "src/adapters/inbound"])
def test_mlflow_prohibido_por_ruff_en_el_nucleo(layer):
    config = (ROOT / layer / "ruff.toml").read_text(encoding="utf-8")
    banned = config.split("[lint.flake8-tidy-imports.banned-api]", 1)[1]
    assert '"mlflow".msg' in banned


def test_el_nucleo_no_importa_mlflow():
    # Desde la semana 5 mlflow se puede usar solo en src/adapters/outbound/observability.py.
    core = [ROOT / "src" / d for d in ("domain", "application", "adapters/inbound")]
    offenders = [p for d in core for p in d.rglob("*.py") if "mlflow" in p.read_text("utf-8")]
    assert offenders == []
