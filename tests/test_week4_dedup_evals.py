"""Práctica Semana 4: suite de evaluación de duplicados, 100 % offline.

Sin Gemini, sin Docker y sin servidor MLflow: corpus con SQLite en memoria e índice falso,
scorers llamados directamente y juez construido sin hacer llamadas de red.
"""

import inspect
from collections import Counter

import pytest

from evals.common import feedback_means, load_golden
from evals.inspect_eval import render_experiment_markdown
from evals.run_dedup_eval import load_dedup_dataset, make_predict_fn
from evals.scorers.dedup_scorers import (
    build_dedup_rationale_judge,
    duplicate_decision_exact,
    short_circuit_strategy,
)
from evals.seed_corpus import (
    QUERY_IDS,
    SEED_IDS,
    load_seed_corpus,
    resolve_eval_database_url,
    seed_eval_corpus,
)
from src.adapters.outbound.factory import create_repository
from src.adapters.outbound.langgraph_duplicate_detector import HeuristicDuplicateDetector
from tests.fakes import InMemorySemanticStore

EVAL_URL = "postgresql://incidentops:incidentops@localhost:5433/incidentops_eval"
APP_URL = "postgresql://incidentops:incidentops@localhost:5432/incidentops"


# --- Corpus semilla --------------------------------------------------------------------

def test_corpus_semilla_tiene_8_incidentes_sin_las_consultas_de_duplicados():
    corpus = load_seed_corpus()
    ids = [c.incident_id for c in corpus]
    assert ids == list(SEED_IDS) and len(ids) == 8
    assert not set(QUERY_IDS) & set(ids)
    inc_1001 = next(c for c in corpus if c.incident_id == "INC-1001")
    assert inc_1001.duplicate_group_key == "payments-gateway:http-502-outage"
    assert all(c.status == "OPEN" and c.title for c in corpus)


def test_seed_eval_corpus_funciona_con_repositorio_e_indice_en_memoria():
    repository = create_repository("sqlite:///:memory:")
    store = InMemorySemanticStore()
    ids = seed_eval_corpus(repository, store)
    assert ids == list(SEED_IDS)
    assert set(store.records) == set(SEED_IDS)
    assert repository.get_incident("INC-1005").recommended_team == "Data-DBA"
    assert repository.get_incident("INC-1006") is None


# --- Guarda de la base de evaluación ---------------------------------------------------

def test_resolve_eval_database_url_acepta_db_eval():
    env = {"EVAL_DATABASE_URL": EVAL_URL, "DATABASE_URL": APP_URL}
    assert resolve_eval_database_url(env) == EVAL_URL


@pytest.mark.parametrize("url", [
    "",
    APP_URL,
    "postgresql://incidentops:incidentops@localhost:5433/incidentops",
    "sqlite:///./local_eval.db",
])
def test_resolve_eval_database_url_rechaza_la_base_operativa_o_vacia(url):
    with pytest.raises(ValueError):
        resolve_eval_database_url({"EVAL_DATABASE_URL": url, "DATABASE_URL": APP_URL})


def test_resolve_eval_database_url_rechaza_si_es_igual_a_database_url():
    with pytest.raises(ValueError):
        resolve_eval_database_url({"EVAL_DATABASE_URL": EVAL_URL, "DATABASE_URL": EVAL_URL})


# --- Golden dataset --------------------------------------------------------------------

def test_golden_de_duplicados_tiene_8_casos_balanceados():
    cases = load_golden("dedup_golden.json")
    assert len(cases) == 8
    assert Counter(c["category"] for c in cases) == {
        "duplicado_lexico": 2, "duplicado_parafraseado": 2,
        "trampa_falso_positivo": 2, "incidente_unico": 2,
    }
    for case in cases:
        assert set(case) == {"case_id", "category", "inputs", "expectations"}
        assert set(case["inputs"]) == {"incident_id", "title", "raw_text", "duplicate_group_key"}
        assert set(case["expectations"]) == {
            "is_duplicate", "duplicate_of", "expected_agent_strategy", "notes"}
        assert case["expectations"]["is_duplicate"] == bool(case["expectations"]["duplicate_of"])
    assert {c["inputs"]["incident_id"] for c in cases} >= set(QUERY_IDS)


def test_load_dedup_dataset_tiene_el_formato_de_mlflow():
    data = load_dedup_dataset()
    assert len(data) == 8 and all(set(r) == {"inputs", "expectations"} for r in data)


# --- Scorers deterministas -------------------------------------------------------------

def test_duplicate_decision_exact_yes_y_no():
    expected = {"is_duplicate": True, "duplicate_of": ["INC-1001"]}
    ok = duplicate_decision_exact(
        outputs={"is_duplicate": True, "duplicate_of": ["INC-1001"]}, expectations=expected)
    wrong = duplicate_decision_exact(
        outputs={"is_duplicate": True, "duplicate_of": ["INC-1005"]}, expectations=expected)
    missed = duplicate_decision_exact(
        outputs={"is_duplicate": False, "duplicate_of": []}, expectations=expected)
    assert ok.value == "yes"
    assert wrong.value == "no" and "INC-1005" in wrong.rationale
    assert missed.value == "no"


@pytest.mark.parametrize("strategy,expected_strategy,value", [
    ("semantic_short_circuit", "semantic_short_circuit", "yes"),
    ("langgraph_agent", "semantic_short_circuit", "no"),
    ("langgraph_agent", "langgraph_agent", "yes"),
    ("semantic_short_circuit", "langgraph_agent", "no"),
    ("heuristic_fallback", "langgraph_agent", "no"),
    ("heuristic", "langgraph_agent", "no"),
])
def test_short_circuit_strategy(strategy, expected_strategy, value):
    feedback = short_circuit_strategy(
        outputs={"strategy": strategy},
        expectations={"expected_agent_strategy": expected_strategy})
    assert feedback.value == value


def test_juez_de_duplicados_se_construye_sin_red(monkeypatch):
    monkeypatch.delenv("GEMINI_JUDGE_MODEL", raising=False)
    judge = build_dedup_rationale_judge(judge_model="gemini-2.5-flash")
    assert judge.name == "dedup_rationale_groundedness"
    assert judge.model == "gemini:/gemini-2.5-flash"
    monkeypatch.setenv("GEMINI_JUDGE_MODEL", "gemini-3.5-flash")
    assert build_dedup_rationale_judge().model == "gemini:/gemini-3.5-flash"


# --- predict_fn y reporte --------------------------------------------------------------

def test_predict_fn_recibe_las_4_llaves_y_devuelve_un_dict():
    repository = create_repository("sqlite:///:memory:")
    seed_eval_corpus(repository)
    predict_fn = make_predict_fn(HeuristicDuplicateDetector(repository))
    assert list(inspect.signature(predict_fn).parameters) == [
        "incident_id", "title", "raw_text", "duplicate_group_key"]
    out = predict_fn(**load_dedup_dataset()[0]["inputs"])
    assert out["is_duplicate"] is True and out["duplicate_of"] == ["INC-1001"]
    assert out["strategy"] == "heuristic"


def test_feedback_means_cuenta_yes_e_ignora_errores():
    means = feedback_means({
        "dedup_rationale_groundedness": ["yes", "yes", "no", "error: 503"],
        "vacio": ["error: cuota"],
    })
    assert means == {"dedup_rationale_groundedness/mean": 2 / 3}


def test_render_experiment_markdown_tabla_y_detalle():
    runs = [
        {"run_name": "dedup_heuristic_baseline", "run_id": "r1",
         "metrics": {"duplicate_decision_exact/mean": 0.75, "short_circuit_strategy/mean": 0.0}},
        {"run_name": "dedup_langgraph_agent", "run_id": "r2",
         "metrics": {"duplicate_decision_exact/mean": 1.0, "short_circuit_strategy/mean": 1.0}},
    ]
    cases = {"dedup_langgraph_agent": [
        {"incident_id": "INC-4102", "inputs": {}, "expectations": {"is_duplicate": False},
         "outputs": {"is_duplicate": False, "strategy": "semantic_short_circuit",
                     "rationale": "Sin candidatos"},
         "feedbacks": [{"name": "short_circuit_strategy", "value": "yes", "rationale": "ok"}]},
        {"incident_id": "INC-1006", "inputs": {}, "expectations": {}, "outputs": {},
         "feedbacks": []},
    ]}
    report = render_experiment_markdown("incidentops-dedup-evals", runs, cases)
    assert "`duplicate_decision_exact/mean`" in report
    assert "| `dedup_heuristic_baseline` | 0.750 | 0.000 |" in report
    assert "| `dedup_langgraph_agent` | 1.000 | 1.000 |" in report
    assert report.index("### INC-1006") < report.index("### INC-4102")
    assert "| `short_circuit_strategy` | yes | ok |" in report
    assert "_Sin trazas registradas para esta corrida._" in report
