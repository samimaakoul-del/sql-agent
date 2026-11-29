"""Scénarios dégradés (étape 2.7) : base coupée, LLM coupé, délai dépassé, SQL invalide."""

from collections.abc import Iterator
from typing import Any

import httpx
import psycopg
import pytest
from fastapi.testclient import TestClient

from sql_agent import health
from sql_agent.api import main
from sql_agent.api.main import app, get_connection
from sql_agent.health import ComponentStatus, check_database, check_llm

client = TestClient(app)


# --- check_llm : Ollama coupé, modèle absent, tout va bien ---


class _Resp:
    def __init__(self, payload: Any, status: int = 200) -> None:
        self._payload, self.status_code = payload, status

    def raise_for_status(self) -> None:
        if self.status_code >= 400:
            raise httpx.HTTPStatusError("erreur", request=None, response=None)  # type: ignore[arg-type]

    def json(self) -> Any:
        return self._payload


def test_llm_coupe(monkeypatch: pytest.MonkeyPatch) -> None:
    def refuse(*args: Any, **kwargs: Any) -> Any:
        raise httpx.ConnectError("connexion refusée")

    monkeypatch.setattr(health.httpx, "get", refuse)
    s = check_llm("http://ollama:11434", "qwen2.5-coder:3b")
    assert not s.ok
    assert "règles uniquement" in s.detail


def test_llm_modele_absent(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        health.httpx, "get", lambda *a, **k: _Resp({"models": [{"name": "llama3:8b"}]})
    )
    s = check_llm("http://ollama:11434", "qwen2.5-coder:3b")
    assert not s.ok
    assert "ollama pull qwen2.5-coder:3b" in s.detail


def test_llm_disponible(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        health.httpx, "get", lambda *a, **k: _Resp({"models": [{"name": "qwen2.5-coder:3b"}]})
    )
    assert check_llm("http://ollama:11434", "qwen2.5-coder:3b").ok


def test_base_injoignable() -> None:
    # port fermé : la connexion échoue immédiatement
    s = check_database("postgresql://agent_ro:agent_ro@127.0.0.1:1/shop")
    assert not s.ok
    assert s.detail.startswith("Base injoignable")


# --- /status : l'API décrit la panne au lieu de tomber ---


@pytest.mark.parametrize(
    ("db_ok", "llm_ok", "mode"),
    [(True, True, "complet"), (True, False, "dégradé"), (False, True, "indisponible")],
)
def test_status_mode(monkeypatch: pytest.MonkeyPatch, db_ok: bool, llm_ok: bool, mode: str) -> None:
    monkeypatch.setattr(main, "check_database", lambda: ComponentStatus(db_ok, "base"))
    monkeypatch.setattr(main, "check_llm", lambda: ComponentStatus(llm_ok, "llm"))
    resp = client.get("/status")
    assert resp.status_code == 200
    assert resp.json()["mode"] == mode


# --- Panne pendant une requête : message clair, pas d'erreur 500 ---


class _BrokenConnection:
    def __init__(self, exc: Exception) -> None:
        self._exc = exc

    def execute(self, *args: Any, **kwargs: Any) -> Any:
        raise self._exc

    def cursor(self, *args: Any, **kwargs: Any) -> Any:
        raise self._exc


def _with_connection(conn: Any) -> Iterator[None]:
    app.dependency_overrides[get_connection] = lambda: conn
    try:
        yield
    finally:
        app.dependency_overrides.clear()


@pytest.fixture
def connexion_perdue() -> Iterator[None]:
    yield from _with_connection(_BrokenConnection(psycopg.OperationalError("server closed")))


@pytest.fixture
def delai_depasse() -> Iterator[None]:
    yield from _with_connection(_BrokenConnection(psycopg.errors.QueryCanceled("timeout")))


@pytest.mark.usefixtures("connexion_perdue")
@pytest.mark.parametrize(
    ("method", "path", "body"),
    [
        ("get", "/slow-queries", None),
        ("post", "/analyze", {"sql": "SELECT * FROM orders WHERE customer_id = 1"}),
        ("post", "/validate", {"sql": "SELECT * FROM orders WHERE customer_id = 1"}),
    ],
)
def test_connexion_perdue_pendant_la_requete_503(method: str, path: str, body: Any) -> None:
    resp = client.request(method.upper(), path, json=body)
    assert resp.status_code == 503
    assert "Connexion à la base perdue" in resp.json()["detail"]


@pytest.mark.usefixtures("delai_depasse")
def test_delai_depasse_504() -> None:
    resp = client.post("/analyze", json={"sql": "SELECT * FROM orders WHERE customer_id = 1"})
    assert resp.status_code == 504
    assert "30 s" in resp.json()["detail"]


@pytest.mark.parametrize(
    "sql", ["SELEC * FROM orders", "", "UPDATE orders SET total = 0", "SELECT 1; SELECT 2"]
)
def test_sql_invalide_422_sans_toucher_la_base(sql: str) -> None:
    # Refusé avant tout appel à la base : la connexion « cassée » n'est jamais utilisée.
    for _ in _with_connection(_BrokenConnection(AssertionError("la base a été appelée"))):
        resp = client.post("/analyze", json={"sql": sql})
    assert resp.status_code == 422
