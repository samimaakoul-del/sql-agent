"""Tests de l'agent LLM (F3/F4).

Le vrai Ollama n'est jamais appelé : on remplace sa réponse par une réponse écrite à
l'avance. Les tests sont donc rapides, reproductibles, et passent dans la CI sans LLM.
"""

from typing import Any

import httpx
import pytest

from sql_agent.analyzer.models import Diagnosis, Finding, IndexCandidate, TableInfo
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
