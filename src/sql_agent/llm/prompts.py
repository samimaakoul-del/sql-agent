"""Construction de la question posée au LLM.

Le LLM ne voit jamais la base : on lui donne la requête, le diagnostic des règles
et le schéma réel des tables. Il ne peut donc proposer que des colonnes qui existent,
et sa proposition est de toute façon vérifiée ensuite (ddl.py puis HypoPG).
"""

from sql_agent.analyzer.models import Diagnosis, TableInfo

SYSTEM = (
    "Tu es un expert PostgreSQL qui aide un développeur à comprendre une requête lente. "
    "Tu réponds uniquement par un objet JSON, en français, sans texte autour. "
    "Tu ne proposes jamais de commande qui modifie des données."
)

_FORMAT = """Réponds avec exactement ce JSON :
{
  "explication": "3 à 5 phrases simples : pourquoi la requête est lente et ce qui l'améliorerait",
  "index": ["CREATE INDEX ON table (colonne)"],
  "reecriture": null
}
Règles :
- "index" : 0 à 2 ordres de la forme CREATE INDEX ON table (col1, col2), avec uniquement
  les tables et colonnes listées ci-dessus. Liste vide si aucun index ne peut aider.
- "reecriture" : une requête SELECT équivalente et plus rapide, ou null.
- N'invente aucune table ni colonne."""


def build_prompt(diagnosis: Diagnosis, tables: dict[str, TableInfo]) -> str:
    """La question complète envoyée au LLM (partie « user »)."""
    lines = [f"Requête :\n{diagnosis.analyzed_query}", ""]

    lines.append(f"Cause détectée par les règles : {diagnosis.primary_cause or 'aucune'}")
    for f in diagnosis.findings:
        lines.append(f"- {f.message}")
    if diagnosis.rewrite_hint:
        lines.append(f"Piste de réécriture : {diagnosis.rewrite_hint}")
    lines.append("")

    lines.append("Tables utilisées (schéma réel) :")
    for name, info in sorted(tables.items()):
        cols = ", ".join(sorted(info.columns))
        indexed = ", ".join(sorted(info.indexed_leading_columns)) or "aucune"
        lines.append(f"- {name} ({int(info.rows)} lignes) : {cols}")
        lines.append(f"  colonnes déjà indexées : {indexed}")
    lines.append("")

    lines.append(_FORMAT)
    return "\n".join(lines)
