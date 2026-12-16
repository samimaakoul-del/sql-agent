"""Le mini-LLM vu par l'agent : même question, même forme de réponse qu'Ollama.

Activé par la variable d'environnement LLM_BACKEND :
- « ollama » (par défaut) : qwen2.5-coder via Ollama ;
- « maison » : le mini-LLM entraîné par l'équipe ;
- « maison-non-entraine » : le même modèle avant entraînement (poids aléatoires), témoin.
"""

from typing import Any

from sql_agent.analyzer.models import Diagnosis, TableInfo
from sql_agent.config import settings
from sql_agent.llm.client import LLMError
from sql_agent.llm.maison.format import build_input, parse_output

NAMES = {"maison": "mini_llm", "maison-non-entraine": "mini_llm_non_entraine"}
LABELS = {"maison": "mini-LLM maison", "maison-non-entraine": "mini-LLM non entraîné"}


def is_active() -> bool:
    return settings.llm_backend in NAMES


def label() -> str:
    return LABELS.get(settings.llm_backend, settings.ollama_model)


def answer(diagnosis: Diagnosis, tables: dict[str, TableInfo]) -> dict[str, Any]:
    """Interroge le mini-LLM ; lève LLMError si ses poids sont absents."""
    from sql_agent.llm.maison.inference import load  # numpy n'est chargé que si besoin

    try:
        model = load(NAMES[settings.llm_backend])
    except OSError as exc:
        raise LLMError(f"Poids du mini-LLM introuvables : {exc}") from exc
    prompt = build_input(
        diagnosis.primary_cause,
        diagnosis.analyzed_query,
        {name: info.columns for name, info in tables.items()},
    )
    return parse_output(model.generate(prompt))
