"""Tests du mini-LLM maison : format, données, génération numpy, branchement dans l'agent."""

import json
from pathlib import Path

import numpy as np
import pytest

from sql_agent.analyzer.models import Diagnosis, TableInfo
from sql_agent.config import settings
from sql_agent.evaluation import comparaison
from sql_agent.evaluation.llm import ddl_to_spec
from sql_agent.llm import LLMError, advise
from sql_agent.llm.maison import backend, data, inference
from sql_agent.llm.maison.format import (
    END,
    VOCAB,
    build_input,
    build_output,
    decode,
    encode,
    parse_output,
    spec_to_ddl,
)
from sql_agent.validator.ddl import parse_index_ddl

ORDERS = {"orders": TableInfo(1e6, frozenset({"id", "customer_id", "status"}), frozenset({"id"}))}


def _diagnosis(cause: str | None = "index_manquant") -> Diagnosis:
    sql = "SELECT * FROM orders WHERE customer_id = 4"
    return Diagnosis(query=sql, analyzed_query=sql, total_cost=1000.0, primary_cause=cause)


# --- Format ------------------------------------------------------------------------------


def test_input_and_output_text() -> None:
    text = build_input("index_manquant", "SELECT  *\nFROM t", {"t": ["b", "a"]})
    assert text == "cause: index_manquant\nsql: SELECT * FROM t\ntables: t(a, b)\n=>\n"
    assert build_output([], "rien").startswith("index: -\n")
    assert decode(encode("abc€")) == "abc?"  # caractère inconnu -> « ? »


@pytest.mark.parametrize(
    ("spec", "ddl"),
    [
        ("orders(customer_id, status)", "CREATE INDEX ON orders (customer_id, status)"),
        ("customers(lower(email))", "CREATE INDEX ON customers ((lower(email)))"),
        ("order_items((unit_price * quantity))", "CREATE INDEX ON order_items ((unit_price * quantity))"),  # noqa: E501
        ("customers(email text_pattern_ops)", "CREATE INDEX ON customers (email text_pattern_ops)"),
        ("pas un index", None),
    ],
)  # fmt: skip
def test_spec_to_ddl(spec: str, ddl: str | None) -> None:
    assert spec_to_ddl(spec) == ddl
    if ddl:  # aller-retour avec la forme des annotations
        assert ddl_to_spec(ddl) == spec


def test_parse_output() -> None:
    text = build_output(["orders(customer_id)", "n'importe quoi"], "Explication.") + "reste"
    answer = parse_output(text)
    assert answer["explication"] == "Explication."
    assert answer["index"] == ["CREATE INDEX ON orders (customer_id)", "n'importe quoi"]
    assert parse_output("charabia") == {"explication": "", "index": [], "reecriture": None}


# --- Données d'entraînement --------------------------------------------------------------


def test_generated_data_is_valid_and_excludes_test2() -> None:
    examples, _ = data.generate(400, seed=1)
    forbidden = data.test2_shapes()
    tables = {
        name: TableInfo(1e6, frozenset(cols), frozenset({"id"}))
        for name, cols in data.SCHEMAS.items()
    }
    for ex in examples:
        assert data.shape(ex.sql) not in forbidden
        for spec in ex.indexes:  # chaque index appris passe le contrôle strict de l'agent
            ddl = spec_to_ddl(spec)
            assert ddl is not None
            parse_index_ddl(ddl, tables)
    assert {ex.cause for ex in examples} >= {"index_manquant", "jointure_inefficace"}


def test_shape_ignores_values() -> None:
    assert data.shape("SELECT * FROM t WHERE a = 'x' AND b = 4.5") == data.shape(
        "select *  from t where a = 'yy' and b = 7"
    )


# --- Génération numpy --------------------------------------------------------------------


def _tiny_weights(path: Path, seed: int = 0) -> None:
    """Petit modèle aléatoire au même format que train.py (sans PyTorch)."""
    r = np.random.default_rng(seed)
    v, d, layers = len(VOCAB), 8, 1
    w: dict[str, np.ndarray] = {
        "tok.weight": r.normal(size=(v, d)),
        "pos.weight": r.normal(size=(64, d)),
        "ln_f.weight": np.ones(d),
        "ln_f.bias": np.zeros(d),
        "head.weight": r.normal(size=(v, d)),
    }
    for name, shape in {
        "ln1.weight": (d,), "ln1.bias": (d,), "qkv.weight": (3 * d, d), "qkv.bias": (3 * d,),
        "proj.weight": (d, d), "proj.bias": (d,), "ln2.weight": (d,), "ln2.bias": (d,),
        "fc.weight": (4 * d, d), "fc.bias": (4 * d,), "out.weight": (d, 4 * d), "out.bias": (d,),
    }.items():  # fmt: skip
        w[f"blocks.0.{name}"] = r.normal(size=shape)
    cfg = {"vocab": v, "block": 64, "layers": layers, "heads": 2, "dim": d}
    np.savez(path, config=json.dumps(cfg), **w)


def test_numpy_generation_with_cache_matches_full_pass(tmp_path: Path) -> None:
    path = tmp_path / "m.npz"
    _tiny_weights(path)
    model = inference.MiniLLM(path)
    prompt = "cause: x\n=>\n"
    out = model.generate(prompt)
    assert len(prompt) + len(out) <= 64 and END not in out
    if out:  # le cache k/v donne le même résultat qu'un calcul complet
        full = model.last_logits(encode(prompt + out[:-1]))
        assert VOCAB[int(np.argmax(full))] == out[-1]


# --- Branchement dans l'agent ------------------------------------------------------------


class _FakeModel:
    def __init__(self, text: str) -> None:
        self.text = text
        self.prompts: list[str] = []

    def generate(self, prompt: str) -> str:
        self.prompts.append(prompt)
        return self.text


def test_agent_uses_maison_backend(monkeypatch: pytest.MonkeyPatch) -> None:
    fake = _FakeModel(build_output(["orders(customer_id)"], "Il manque un index."))
    monkeypatch.setattr(settings, "llm_backend", "maison")
    monkeypatch.setattr(inference, "load", lambda name: fake)
    advice = advise(_diagnosis(), ORDERS)
    assert advice.indexes == ["CREATE INDEX ON orders (customer_id)"]
    assert advice.model == "mini-LLM maison"
    assert fake.prompts[0].startswith("cause: index_manquant\nsql: SELECT * FROM orders")


def test_untrained_model_falls_back_to_rules(monkeypatch: pytest.MonkeyPatch) -> None:
    fake = _FakeModel("xq#e!")  # un modèle non entraîné écrit du charabia
    monkeypatch.setattr(settings, "llm_backend", "maison-non-entraine")
    monkeypatch.setattr(inference, "load", lambda name: fake)
    with pytest.raises(LLMError):
        advise(_diagnosis(), ORDERS)
    assert len(fake.prompts) == 2  # une nouvelle tentative, puis abandon propre


def test_missing_weights(monkeypatch: pytest.MonkeyPatch) -> None:
    def missing(name: str) -> None:
        raise OSError("absent")

    monkeypatch.setattr(settings, "llm_backend", "maison")
    monkeypatch.setattr(inference, "load", missing)
    with pytest.raises(LLMError, match="introuvables"):
        backend.answer(_diagnosis(), ORDERS)


def test_shipped_weights_load() -> None:
    model = inference.load("mini_llm")
    assert model.cfg["vocab"] == len(VOCAB)


# --- Comparaison -------------------------------------------------------------------------


def test_comparison_summary() -> None:
    base = {"expected_cause": None, "found_cause": None, "index_ok": True, "rejected": 0}
    results = [
        {**base, "id": "U01", "source": "llm", "proposed": ["CREATE INDEX ON orders "
         "(customer_id, status)"], "llm_seconds": 1.0},
        {**base, "id": "U02", "source": "règles", "proposed": [], "llm_seconds": None,
         "llm_message": "Réponse sans explication."},
        {**base, "id": "U13", "source": "règles", "proposed": [], "llm_seconds": None,
         "llm_message": "Aucun problème détecté par les règles : le LLM n'est pas sollicité."},
    ]  # fmt: skip
    s = comparaison.summarize(results)
    assert (s["appels"], s["utilisables"], s["index_bons"], s["valides"]) == (2, 1, 1, 1)
    assert "non mesuré" in comparaison.report([("X", None), ("Y", s)])
