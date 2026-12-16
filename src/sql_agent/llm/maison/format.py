"""Format texte du mini-LLM, identique à l'entraînement et dans l'API.

Entrée (ce que le modèle lit) :
    cause: index_manquant
    sql: SELECT * FROM orders WHERE customer_id = 4242
    tables: orders(created_at, customer_id, id, status, total)
    =>
Sortie (ce qu'il doit écrire), terminée par END :
    index: orders(customer_id)
    explication: La table orders est lue en entier ...

Le modèle travaille caractère par caractère : son vocabulaire est fixe (VOCAB) et tout
caractère inconnu est remplacé par « ? ».
"""

import re
import string
from collections.abc import Iterable, Mapping
from typing import Any

END = "¤"  # fin de la réponse
UNKNOWN = "?"
VOCAB = sorted(set(string.printable) - set("\t\r\x0b\x0c") | set("éèêëàâçùûüîïôœÉÈÀÇ«»’" + END))
STOI = {c: i for i, c in enumerate(VOCAB)}

MAX_SQL = 260  # au-delà, la requête est coupée (le modèle a un contexte limité)


def encode(text: str) -> list[int]:
    unknown = STOI[UNKNOWN]
    return [STOI.get(c, unknown) for c in text]


def decode(ids: Iterable[int]) -> str:
    return "".join(VOCAB[i] for i in ids)


def build_input(cause: str | None, sql: str, tables: Mapping[str, Iterable[str]]) -> str:
    """Texte d'entrée : cause des règles, requête et colonnes des tables utilisées."""
    sql = " ".join(sql.split())[:MAX_SQL]
    schema = " ; ".join(f"{t}({', '.join(sorted(cols))})" for t, cols in sorted(tables.items()))
    return f"cause: {cause or 'aucune'}\nsql: {sql}\ntables: {schema}\n=>\n"


def build_output(indexes: list[str], explanation: str) -> str:
    """Texte de sortie attendu (pour l'entraînement)."""
    return f"index: {' | '.join(indexes) or '-'}\nexplication: {explanation}{END}"


def split_columns(cols: str) -> list[str]:
    """Découpe « a, lower(b) » sur les virgules de premier niveau seulement."""
    parts, depth, cur = [], 0, ""
    for ch in cols:
        if ch == "," and depth == 0:
            parts.append(cur.strip())
            cur = ""
            continue
        depth += ch == "("
        depth -= ch == ")"
        cur += ch
    if cur.strip():
        parts.append(cur.strip())
    return parts


_SPEC = re.compile(r"^\s*(\w+)\s*\((.*)\)\s*$")


def spec_to_ddl(spec: str) -> str | None:
    """« orders(customer_id) » -> « CREATE INDEX ON orders (customer_id) » (None si illisible)."""
    m = _SPEC.match(spec)
    if not m:
        return None
    cols = []
    for c in split_columns(m.group(2)):
        # une expression (lower(email), (a * b)) doit être entre parenthèses dans CREATE INDEX
        cols.append(f"({c})" if "(" in c and not c.startswith("(") else c)
    return f"CREATE INDEX ON {m.group(1)} ({', '.join(cols)})" if cols else None


def parse_output(text: str) -> dict[str, Any]:
    """Transforme la sortie du modèle en la même réponse JSON que celle demandée à Ollama."""
    text = text.split(END)[0]
    index_line = re.search(r"index:\s*(.*)", text)
    expl = re.search(r"explication:\s*(.*)", text, re.DOTALL)
    specs = []
    if index_line and index_line.group(1).strip() not in ("", "-"):
        specs = [s.strip() for s in index_line.group(1).split("|")]
    ddls = [d for d in (spec_to_ddl(s) for s in specs) if d]
    # Une ligne d'index illisible est gardée telle quelle : le contrôle ddl.py la refusera.
    ddls += [s for s in specs if spec_to_ddl(s) is None]
    return {
        "explication": expl.group(1).strip() if expl else "",
        "index": ddls,
        "reecriture": None,
    }
