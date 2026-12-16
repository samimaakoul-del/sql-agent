"""Tableau de comparaison des moteurs de l'agent sur test2 (demande du jury).

Lit les résultats déjà mesurés par `python -m sql_agent.evaluation.llm` :
- results/resultats_LLM_maison-non-entraine.json : mini-LLM avant entraînement (témoin) ;
- results/resultats_LLM_maison.json : mini-LLM entraîné par l'équipe ;
- results/resultats_LLM.json : qwen2.5-coder:3b via Ollama.

Lancer :  python -m sql_agent.evaluation.comparaison
"""

from __future__ import annotations

import json
import statistics
from pathlib import Path
from typing import Any

from sql_agent.evaluation.llm import ddl_to_spec
from sql_agent.evaluation.run import _load_split

ENGINES = [
    ("Mini-LLM non entraîné (poids aléatoires)", "resultats_LLM_maison-non-entraine.json"),
    ("Mini-LLM maison (0,9 M paramètres, entraîné)", "resultats_LLM_maison.json"),
    ("qwen2.5-coder:3b (Ollama)", "resultats_LLM.json"),
]


def _called(r: dict[str, Any]) -> bool:
    """Le modèle a-t-il été sollicité (les règles voyaient un problème) ?"""
    if r["source"] == "llm":
        return True
    return bool(r.get("llm_message")) and "pas sollicité" not in r["llm_message"]


def summarize(results: list[dict[str, Any]]) -> dict[str, Any]:
    queries = {q.id: q for q in _load_split("dataset_test2.json")}
    called = [r for r in results if _called(r)]
    used = [r for r in called if r["source"] == "llm"]
    proposed = sum(len(r["proposed"]) for r in used)
    rejected = sum(r["rejected"] for r in used)
    good = sum(
        queries[r["id"]].indexes_match({s for s in map(ddl_to_spec, r["proposed"]) if s})
        for r in used
    )
    times = [r["llm_seconds"] for r in used if r.get("llm_seconds") is not None]
    return {
        "appels": len(called),
        "utilisables": len(used),
        "index_bons": good,
        "proposes": proposed,
        "valides": proposed - rejected,
        "c2": sum(r["found_cause"] == r["expected_cause"] for r in results),
        "c3": sum(r["index_ok"] for r in results),
        "n": len(results),
        "temps": statistics.median(times) if times else None,
        "max": max(times) if times else None,
    }


def report(rows: list[tuple[str, dict[str, Any] | None]]) -> str:
    lines = [
        "# Comparaison des moteurs de l'agent (jeu test2)",
        "",
        "*Généré par `python -m sql_agent.evaluation.comparaison`. Méthode : docs/MINI_LLM.md.*",
        "",
        "Le moteur n'est sollicité que si les règles voient un problème. « Réponses",
        "utilisables » : réponses bien formées (sinon, nouvelle tentative puis repli sur les",
        "règles). « Index proposés corrects » : les index écrits **par le modèle lui-même** sont",
        "ceux de l'annotation. C2 et C3 concernent l'agent entier (règles + modèle + HypoPG).",
        "",
        "| Moteur | Réponses utilisables | Index proposés corrects | Index proposés valides "
        "(C4) | C2 cause | C3 index retenu | Temps du modèle (médiane / max) |",
        "|---|---|---|---|---|---|---|",
    ]
    for name, s in rows:
        if s is None:
            lines.append(f"| {name} | non mesuré | | | | | |")
            continue
        t = f"{s['temps']:.1f} s / {s['max']:.1f} s" if s["temps"] is not None else "–"
        lines.append(
            f"| {name} | {s['utilisables']}/{s['appels']} | {s['index_bons']}/{s['appels']} | "
            f"{s['valides']}/{s['proposes']} | {s['c2']}/{s['n']} | {s['c3']}/{s['n']} | {t} |"
        )
    return "\n".join(lines) + "\n"


def main() -> None:
    out = Path("results")
    rows: list[tuple[str, dict[str, Any] | None]] = []
    for name, file in ENGINES:
        path = out / file
        data = json.loads(path.read_text(encoding="utf-8")) if path.exists() else None
        rows.append((name, summarize(data) if data else None))
    (out / "comparaison_LLM.md").write_text(report(rows), encoding="utf-8")
    print(report(rows))


if __name__ == "__main__":
    main()
