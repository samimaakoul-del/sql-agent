"""Tests de l'agent LLM (F3/F4).

Le vrai Ollama n'est jamais appelé : on remplace sa réponse par une réponse écrite à
l'avance. Les tests sont donc rapides, reproductibles, et passent dans la CI sans LLM.
"""

from collections.abc import Iterator
from pathlib import Path
from typing import Any

import httpx
import psycopg
import pytest
from fastapi.testclient import TestClient

from sql_agent.analyzer.models import Diagnosis, Finding, IndexCandidate, TableInfo
from sql_agent.api.main import app
from sql_agent.config import settings
from sql_agent.llm import LLMError, advise, client, rules_explanation
from sql_agent.llm.prompts import build_prompt

DIAG = Diagnosis(
    query="SELECT * FROM orders WHERE customer_id = 42",
    analyzed_query="SELECT * FROM orders WHERE customer_id = 42",
    total_cost=45000.0,
    primary_cause="index_manquant",
    findings=[
        Finding(
            "index_manquant",
            "orders",
            "Parcours complet de orders (2 M lignes) : filtre sur customer_id sans index.",
            IndexCandidate("orders", ("customer_id",)),
        )
    ],
    candidates=[IndexCandidate("orders", ("customer_id",))],
)
TABLES = {
    "orders": TableInfo(2_000_000, frozenset({"id", "customer_id", "status"}), frozenset({"id"}))
}

GOOD = {
    "explication": "La table orders est lue en entier.",
    "index": ["CREATE INDEX ON orders (customer_id)"],
    "reecriture": None,
}


class FakeLLM:
    """Un faux LLM qui renvoie les réponses données, dans l'ordre, et compte ses appels."""

    def __init__(self, *answers: dict[str, Any] | Exception) -> None:
        self.answers = list(answers)
        self.calls = 0

    def __call__(self, system: str, user: str) -> dict[str, Any]:
        self.calls += 1
        answer = self.answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer


# --- La question posée au LLM ---


def test_prompt_contient_requete_diagnostic_et_schema() -> None:
    prompt = build_prompt(DIAG, TABLES)
    assert "customer_id = 42" in prompt
    assert "index_manquant" in prompt
    assert "customer_id, id, status" in prompt  # colonnes réelles, triées
    assert "colonnes déjà indexées : id" in prompt
    assert '"explication"' in prompt


# --- L'agent : réponse correcte, nouvelle tentative, abandon ---


def test_reponse_correcte(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(client, "ollama_chat", FakeLLM(GOOD))
    advice = advise(DIAG, TABLES)
    assert advice.explanation == "La table orders est lue en entier."
    assert advice.indexes == ["CREATE INDEX ON orders (customer_id)"]
    assert advice.attempts == 1


def test_nouvelle_tentative_puis_succes(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(client, "ollama_chat", FakeLLM({"bla": 1}, GOOD))
    assert advise(DIAG, TABLES).attempts == 2


def test_deux_echecs_abandon_propre(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(client, "ollama_chat", FakeLLM(LLMError("coupé"), {"explication": ""}))
    with pytest.raises(LLMError):
        advise(DIAG, TABLES)


def test_reponse_nettoyee(monkeypatch: pytest.MonkeyPatch) -> None:
    answer = {
        "explication": "  Explication.  ",
        "index": "CREATE INDEX ON orders (status)",  # une chaîne au lieu d'une liste
        "reecriture": "DELETE FROM orders",  # pas une lecture : ignorée
    }
    monkeypatch.setattr(client, "ollama_chat", FakeLLM(answer))
    advice = advise(DIAG, TABLES)
    assert advice.explanation == "Explication."
    assert advice.indexes == ["CREATE INDEX ON orders (status)"]
    assert advice.rewrite is None


def test_au_plus_deux_index(monkeypatch: pytest.MonkeyPatch) -> None:
    answer = {**GOOD, "index": [f"CREATE INDEX ON orders (c{i})" for i in range(5)]}
    monkeypatch.setattr(client, "ollama_chat", FakeLLM(answer))
    assert len(advise(DIAG, TABLES).indexes) == 2


def test_explication_de_secours_sans_llm() -> None:
    assert "customer_id sans index" in rules_explanation(DIAG)


# --- Le client Ollama ---


class _Resp:
    def __init__(self, content: str) -> None:
        self._content = content

    def raise_for_status(self) -> None:
        pass

    def json(self) -> dict[str, Any]:
        return {"message": {"content": self._content}}


def test_client_lit_le_json(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(client.httpx, "post", lambda *a, **k: _Resp('{"explication": "ok"}'))
    assert client.ollama_chat("s", "u") == {"explication": "ok"}


def test_client_json_invalide(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(client.httpx, "post", lambda *a, **k: _Resp("pas du json"))
    with pytest.raises(LLMError):
        client.ollama_chat("s", "u")


def test_client_ollama_coupe(monkeypatch: pytest.MonkeyPatch) -> None:
    def refuse(*a: Any, **k: Any) -> None:
        raise httpx.ConnectError("connexion refusée")

    monkeypatch.setattr(client.httpx, "post", refuse)
    with pytest.raises(LLMError):
        client.ollama_chat("s", "u")


# --- Route /explain (nécessite la base de démo ; le LLM reste simulé) ---


def _base_disponible() -> bool:
    try:
        with psycopg.connect(settings.database_url, connect_timeout=2):
            return True
    except psycopg.Error:
        return False


integration = pytest.mark.skipif(not _base_disponible(), reason="base de démo non démarrée")
SLOW_SQL = "SELECT * FROM orders WHERE customer_id = 42"


@pytest.fixture
def api(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    monkeypatch.setattr(settings, "audit_log", str(tmp_path / "audit.jsonl"))
    yield TestClient(app)


@integration
def test_explain_avec_llm(api: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(client, "ollama_chat", FakeLLM(GOOD))
    body = api.post("/explain", json={"sql": SLOW_SQL}).json()
    assert body["source"] == "llm"
    assert body["explanation"] == GOOD["explication"]
    assert body["validation"]["accepted"] == ["CREATE INDEX ON orders (customer_id)"]


@integration
def test_explain_llm_coupe_mode_degrade(api: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(client, "ollama_chat", FakeLLM(LLMError("coupé"), LLMError("coupé")))
    resp = api.post("/explain", json={"sql": SLOW_SQL})
    assert resp.status_code == 200
    body = resp.json()
    assert body["source"] == "règles"
    assert "coupé" in body["llm_message"]
    assert body["validation"]["accepted"] == ["CREATE INDEX ON orders (customer_id)"]


@integration
def test_explain_index_invente_refuse(api: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    answer = {**GOOD, "index": ["CREATE INDEX ON orders (colonne_inventee)", "DROP TABLE orders"]}
    monkeypatch.setattr(client, "ollama_chat", FakeLLM(answer))
    body = api.post("/explain", json={"sql": SLOW_SQL}).json()
    assert len(body["rejected_indexes"]) == 2
    # les index des règles sont toujours mesurés, en plus de ceux du LLM
    assert body["validation"]["accepted"] == ["CREATE INDEX ON orders (customer_id)"]


@integration
def test_explain_sans_probleme_llm_non_sollicite(
    api: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    llm = FakeLLM(GOOD)
    monkeypatch.setattr(client, "ollama_chat", llm)
    body = api.post("/explain", json={"sql": "SELECT * FROM orders WHERE id = 5"}).json()
    assert body["source"] == "règles"
    assert llm.calls == 0


def test_explain_refuse_une_ecriture(api: TestClient) -> None:
    from sql_agent.api.main import get_connection

    app.dependency_overrides[get_connection] = lambda: None  # jamais utilisée
    try:
        resp = api.post("/explain", json={"sql": "DROP TABLE orders"})
    finally:
        app.dependency_overrides.clear()
    assert resp.status_code == 422
