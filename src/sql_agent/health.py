"""État des composants (scénarios dégradés, étape 2.7).

L'agent doit continuer à rendre service quand une pièce manque :
- base injoignable  -> l'API répond quand même et dit clairement ce qui ne va pas ;
- LLM (Ollama) coupé -> le diagnostic par règles et la validation HypoPG restent disponibles,
  seule l'explication en langage naturel est perdue.
"""

from dataclasses import dataclass

import httpx
import psycopg

from sql_agent.config import settings
from sql_agent.db import connect


@dataclass(frozen=True)
class ComponentStatus:
    ok: bool
    detail: str


def check_database(url: str | None = None) -> ComponentStatus:
    """La base répond-elle ? (connexion lecture seule + SELECT 1, délai court)."""
    try:
        with connect(url) as conn:
            conn.execute("SELECT 1")
    except psycopg.Error as exc:
        first_line = str(exc).strip().splitlines()[0] if str(exc).strip() else type(exc).__name__
        return ComponentStatus(False, f"Base injoignable : {first_line}")
    return ComponentStatus(True, "Base joignable (lecture seule).")


def check_llm(url: str | None = None, model: str | None = None) -> ComponentStatus:
    """Ollama répond-il, et le modèle attendu est-il installé ?"""
    url = url or settings.ollama_url
    model = model or settings.ollama_model
    try:
        resp = httpx.get(f"{url.rstrip('/')}/api/tags", timeout=2)
        resp.raise_for_status()
        names = {m.get("name") for m in resp.json().get("models", [])}
    except (httpx.HTTPError, ValueError):
        return ComponentStatus(
            False,
            f"LLM injoignable ({url}) : mode dégradé, diagnostic par règles uniquement.",
        )
    if model not in names:
        return ComponentStatus(
            False,
            f"Ollama répond mais le modèle {model} n'est pas installé "
            f"(ollama pull {model}) : diagnostic par règles uniquement.",
        )
    return ComponentStatus(True, f"LLM disponible ({model}).")
