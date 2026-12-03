"""Appel à Ollama (LLM local) : une question, une réponse JSON.

On utilise l'API /api/chat d'Ollama avec format="json" : le modèle est obligé de
répondre en JSON, ce qui rend sa réponse lisible par le programme.
"""

import json
from typing import Any

import httpx

from sql_agent.config import settings


class LLMError(Exception):
    """Le LLM est injoignable ou sa réponse est inutilisable."""


def ollama_chat(system: str, user: str) -> dict[str, Any]:
    """Envoie la question au modèle et renvoie sa réponse JSON (un dictionnaire)."""
    payload = {
        "model": settings.ollama_model,
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ],
        "format": "json",
        "stream": False,
        "options": {"temperature": 0},  # même question -> même réponse (reproductible)
    }
    try:
        resp = httpx.post(
            f"{settings.ollama_url.rstrip('/')}/api/chat",
            json=payload,
            timeout=settings.llm_timeout,
        )
        resp.raise_for_status()
        content = resp.json()["message"]["content"]
    except (httpx.HTTPError, KeyError, ValueError) as exc:
        raise LLMError(f"Ollama injoignable ou réponse inattendue : {exc}") from exc
    try:
        answer = json.loads(content)
    except json.JSONDecodeError as exc:
        raise LLMError("Le LLM n'a pas répondu en JSON valide.") from exc
    if not isinstance(answer, dict):
        raise LLMError("Le LLM n'a pas répondu par un objet JSON.")
    return answer
