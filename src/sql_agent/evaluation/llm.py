"""Évaluation de l'agent complet, LLM compris (route /explain) : C3, C4 et surtout C6.

L'évaluation principale (run.py) mesure les règles + HypoPG en quelques secondes.
Celle-ci interroge le vrai LLM : elle prend plusieurs minutes et demande Ollama.

Lancer (API démarrée avec Docker) :  python -m sql_agent.evaluation.llm
"""

from __future__ import annotations

import argparse
import json
import os
import re
import statistics
import time
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path

import httpx

from sql_agent.evaluation.run import C6_TARGETS, _load_split
from sql_agent.llm.maison.format import split_columns

API_URL = os.getenv("API_URL", "http://localhost:8000")


@dataclass
class LLMResult:
    id: str
    expected_cause: str | None
    found_cause: str | None
    source: str  # « llm » ou « règles »
    seconds: float  # durée totale de /explain, vue par l'utilisateur
    llm_seconds: float | None
    proposed: list[str]  # index proposés par le LLM
    rejected: int  # propositions refusées par le contrôle (ddl.py)
    accepted: list[str]  # index retenus par HypoPG
    index_ok: bool
    explanation: str
    proposed_ok: bool | None = None  # les index proposés PAR LE MODÈLE sont-ils les bons ?
    llm_message: str | None = None  # pourquoi le modèle n'a pas été utilisé


_DDL = re.compile(
    r"(?is)^\s*create\s+index\s+(?:\w+\s+)?on\s+(?:public\.)?(\w+)\s*\((.*)\)\s*;?\s*$"
)


def ddl_to_spec(ddl: str) -> str | None:
    """« CREATE INDEX ON t (a, (lower(b))) » -> « t(a, lower(b)) », la forme des annotations."""
    m = _DDL.match(ddl)
    if not m:
        return None
    cols = []
    for raw in split_columns(m.group(2)):
        c = " ".join(raw.lower().split())
        if c.startswith("(") and c.endswith(")"):
            c = c[1:-1].strip()
        if re.search(r"[*/+-]", c) and "(" not in c:
            c = f"({c})"  # un calcul garde ses parenthèses : order_items((a * b))
        cols.append(c)
    return f"{m.group(1).lower()}({', '.join(cols)})"


def measure(api_url: str = API_URL) -> list[LLMResult]:
    results = []
    for q in _load_split("dataset_test2.json"):
        start = time.perf_counter()
        resp = httpx.post(f"{api_url}/explain", json={"sql": q.sql}, timeout=300)
        seconds = time.perf_counter() - start
        resp.raise_for_status()
        body = resp.json()
        validation = body["validation"]
        accepted = [
            e["index"] for e in validation["evaluations"] if e["ddl"] in validation["accepted"]
        ]
        results.append(
            LLMResult(
                id=q.id,
                expected_cause=q.cause,
                found_cause=body["primary_cause"],
                source=body["source"],
                seconds=round(seconds, 1),
                llm_seconds=body["llm_seconds"],
                proposed=body["proposed_indexes"] if body["source"] == "llm" else [],
                rejected=len(body["rejected_indexes"]),
                accepted=accepted,
                index_ok=q.indexes_match(set(accepted)),
                explanation=body["explanation"],
                proposed_ok=q.indexes_match(
                    {s for s in map(ddl_to_spec, body["proposed_indexes"]) if s}
                )
                if body["source"] == "llm"
                else None,
                llm_message=body.get("llm_message"),
            )
        )
        print(f"{q.id} {body['source']:7} {seconds:5.1f} s  {body['primary_cause']}")
    return results


def report(results: list[LLMResult]) -> str:
    llm = [r for r in results if r.source == "llm"]
    times = [r.seconds for r in llm]
    proposed = sum(len(r.proposed) for r in llm)
    rejected = sum(r.rejected for r in llm)
    l2, l3 = C6_TARGETS
    lines = [
        "# Évaluation de l'agent complet avec le LLM (route /explain)",
        "",
        f"*Généré le {datetime.now():%Y-%m-%d %H:%M} par `python -m sql_agent.evaluation.llm`.*",
        "",
        "Jeu : **test2** (20 requêtes inédites, dont 4 pièges). Le LLM n'est appelé que si les",
        "règles voient un problème ; sinon la réponse vient des règles (`source = règles`).",
        "",
        "## Synthèse",
        "",
        "| Critère | Résultat | Cible L3 |",
        "|---|---|---|",
        f"| C2 Bonne cause | **{sum(r.found_cause == r.expected_cause for r in results)}/"
        f"{len(results)}** | ≥ 85 % |",
        f"| C3 Index utile retenu | **{sum(r.index_ok for r in results)}/{len(results)}** "
        "| ≥ 80 % |",
        f"| C4 Index proposés par le LLM valides | **{proposed - rejected}/{proposed}** | ≥ 95 % |",
        f"| C6 Temps avec le LLM ({len(llm)} appels) | **médiane "
        f"{statistics.median(times):.1f} s, max {max(times):.1f} s** | < {l3:.0f} s "
        f"(L2 < {l2:.0f} s) |"
        if times
        else "| C6 Temps avec le LLM | aucun appel au LLM | – |",
        "",
        "## Détail",
        "",
        "| Id | Cause attendue | Cause trouvée | Source | Durée | Index proposés (LLM) | "
        "Refusés | Index retenus | OK |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    for r in results:
        lines.append(
            f"| {r.id} | {r.expected_cause or '(aucune)'} | {r.found_cause or '(aucune)'} | "
            f"{r.source} | {r.seconds} s | {'<br>'.join(r.proposed) or '–'} | {r.rejected} | "
            f"{'<br>'.join(r.accepted) or '–'} | {'✅' if r.index_ok else '❌'} |"
        )
    lines += ["", "## Explications du LLM", ""]
    for r in llm:
        lines.append(f"- **{r.id}** : {r.explanation}")
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Évalue l'agent complet avec le LLM.")
    parser.add_argument("--out", default="results", help="dossier de sortie")
    parser.add_argument(
        "--suffixe", default="", help="ex. « maison » : écrit resultats_LLM_maison.md/.json"
    )
    args = parser.parse_args(argv)
    results = measure()
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    name = f"resultats_LLM_{args.suffixe}" if args.suffixe else "resultats_LLM"
    (out / f"{name}.md").write_text(report(results), encoding="utf-8")
    (out / f"{name}.json").write_text(
        json.dumps([asdict(r) for r in results], ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(f"Rapport écrit dans {out / (name + '.md')}")


if __name__ == "__main__":
    main()
