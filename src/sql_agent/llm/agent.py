"""F3/F4 - L'agent LLM : explique la cause (F3) et propose des index ou une réécriture (F4).

Le LLM ne décide de rien :
- ses index sont contrôlés (ddl.py) puis mesurés avec HypoPG avant d'être recommandés ;
- sa réécriture n'est jamais exécutée, elle est seulement montrée ;
- s'il est coupé ou répond mal, on garde le diagnostic par règles (mode dégradé).
"""

import time
from dataclasses import dataclass, field
from typing import Any

from sql_agent.analyzer.models import Diagnosis, TableInfo
from sql_agent.llm import client
from sql_agent.llm.maison import backend as maison
from sql_agent.llm.prompts import SYSTEM, build_prompt

ATTEMPTS = 2  # une nouvelle tentative si la réponse est inutilisable, puis abandon propre


@dataclass
class LLMAdvice:
    """Ce que le LLM a répondu, déjà nettoyé."""

    explanation: str
    indexes: list[str] = field(default_factory=list)
    rewrite: str | None = None
    model: str = ""
    seconds: float = 0.0
    attempts: int = 1


def _clean(answer: dict[str, Any]) -> tuple[str, list[str], str | None]:
    """Vérifie la forme de la réponse ; lève LLMError si elle est inutilisable."""
    explanation = answer.get("explication")
    if not isinstance(explanation, str) or not explanation.strip():
        raise client.LLMError("Réponse sans explication.")
    raw_indexes = answer.get("index") or []
    if isinstance(raw_indexes, str):
        raw_indexes = [raw_indexes]
    if not isinstance(raw_indexes, list):
        raise client.LLMError("Le champ « index » n'est pas une liste.")
    indexes = [i.strip() for i in raw_indexes if isinstance(i, str) and i.strip()][:2]
    rewrite = answer.get("reecriture")
    if not isinstance(rewrite, str) or not rewrite.strip().lower().startswith(("select", "with")):
        rewrite = None  # on ne garde qu'une requête de lecture
    return explanation.strip(), indexes, rewrite


def advise(diagnosis: Diagnosis, tables: dict[str, TableInfo]) -> LLMAdvice:
    """Demande au LLM une explication et des propositions. Lève LLMError en cas d'échec."""
    user = build_prompt(diagnosis, tables)
    start = time.perf_counter()
    last_error: client.LLMError | None = None
    for attempt in range(1, ATTEMPTS + 1):
        try:
            raw = (
                maison.answer(diagnosis, tables)
                if maison.is_active()
                else (client.ollama_chat(SYSTEM, user))
            )
            explanation, indexes, rewrite = _clean(raw)
        except client.LLMError as exc:
            last_error = exc
            continue
        return LLMAdvice(
            explanation=explanation,
            indexes=indexes,
            rewrite=rewrite,
            model=maison.label(),
            seconds=round(time.perf_counter() - start, 1),
            attempts=attempt,
        )
    assert last_error is not None
    raise last_error


def rules_explanation(diagnosis: Diagnosis) -> str:
    """Explication de secours, sans LLM : les messages des règles."""
    if not diagnosis.findings:
        return "Aucun problème détecté dans le plan d'exécution."
    return " ".join(f.message for f in diagnosis.findings)
