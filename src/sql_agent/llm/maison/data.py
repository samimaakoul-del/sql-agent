"""Jeu d'entraînement synthétique du mini-LLM.

Des exemples (requête lente -> index + explication) sont générés à partir de modèles de
requêtes, sur le schéma de la base de démo ET sur des schémas inventés (users, invoices,
events…). Les schémas inventés obligent le modèle à recopier les noms de tables et de
colonnes lus dans la question, au lieu de les apprendre par cœur.

Règle d'honnêteté : les modèles de requêtes ont été écrits à partir des 6 causes et des
jeux dev/test. Le jeu test2 sert uniquement à la mesure : tout exemple généré qui a la
même forme qu'une requête de test2 (mêmes mots, valeurs mises à part) est retiré.

Lancer :  python -m sql_agent.llm.maison.data   (écrit data/mini_llm/train.jsonl)
"""

from __future__ import annotations

import json
import random
import re
from dataclasses import dataclass
from pathlib import Path

from sql_agent.llm.maison.format import build_input, build_output

# --- Schémas -----------------------------------------------------------------------------
# type de colonne : id, fk:<table>, cat, email, text, ts, num, int

SCHEMAS: dict[str, dict[str, str]] = {
    # base de démo
    "customers": {"id": "id", "email": "email", "full_name": "text", "country": "cat",
                  "created_at": "ts"},
    "orders": {"id": "id", "customer_id": "fk:customers", "status": "cat", "created_at": "ts",
               "total": "num"},
    "order_items": {"id": "id", "order_id": "fk:orders", "product_id": "fk:products",
                    "quantity": "int", "unit_price": "num"},
    "products": {"id": "id", "name": "text", "category": "cat", "price": "num"},
    # schémas inventés
    "users": {"id": "id", "username": "text", "email": "email", "city": "cat",
              "signup_date": "ts"},
    "invoices": {"id": "id", "client_id": "fk:users", "amount": "num", "issued_at": "ts",
                 "state": "cat"},
    "payments": {"id": "id", "invoice_id": "fk:invoices", "method": "cat", "paid_at": "ts",
                 "amount": "num"},
    "events": {"id": "id", "user_id": "fk:users", "kind": "cat", "happened_at": "ts",
               "score": "int"},
    "tickets": {"id": "id", "author_id": "fk:users", "priority": "cat", "opened_at": "ts",
                "title": "text"},
    "books": {"id": "id", "title": "text", "author": "text", "genre": "cat",
              "published_at": "ts", "price": "num"},
    "reviews": {"id": "id", "book_id": "fk:books", "user_id": "fk:users", "rating": "int",
                "written_at": "ts"},
    "employees": {"id": "id", "dept_id": "fk:departments", "last_name": "text",
                  "email": "email", "hired_at": "ts", "salary": "num"},
    "departments": {"id": "id", "name": "text", "site": "cat"},
    "shipments": {"id": "id", "order_ref": "fk:orders", "carrier": "cat", "shipped_at": "ts",
                  "weight": "num"},
}  # fmt: skip

CATEGORIES = {
    "status": ["pending", "shipped", "delivered", "cancelled"],
    "country": ["MA", "FR", "ES", "DE", "SN"],
    "category": ["sport", "books", "garden", "toys", "food"],
    "city": ["Rabat", "Casablanca", "Paris", "Lyon"],
    "state": ["paid", "late", "draft"],
    "method": ["card", "cash", "transfer"],
    "kind": ["login", "click", "purchase"],
    "priority": ["low", "high", "urgent"],
    "genre": ["roman", "polar", "bd"],
    "site": ["nord", "sud"],
    "carrier": ["dhl", "ups", "poste"],
}


def cols_of(table: str, *types: str) -> list[str]:
    return [c for c, t in SCHEMAS[table].items() if t.split(":")[0] in types]


def value(r: random.Random, table: str, col: str) -> str:
    kind = SCHEMAS[table][col].split(":")[0]
    if kind in ("id", "fk"):
        return str(r.randint(1, 99999))
    if kind == "int":
        return str(r.randint(1, 10))
    if kind == "num":
        return r.choice([str(r.randint(10, 999)), f"{r.randint(10, 999)}.{r.randint(0, 99)}"])
    if kind == "cat":
        return f"'{r.choice(CATEGORIES.get(col, ['a', 'b', 'c']))}'"
    if kind == "email":
        return f"'{r.choice(['client', 'user', 'contact'])}{r.randint(1, 99999)}@example.com'"
    if kind == "text":
        return f"'{r.choice(['Alpha', 'Nora', 'Lune', 'Atlas'])} {r.randint(1, 999)}'"
    # ts
    return r.choice(
        [
            f"now() - interval '{r.randint(1, 90)} days'",
            f"now() - interval '{r.randint(1, 48)} hours'",
            f"'2025-{r.randint(1, 12):02d}-{r.randint(1, 28):02d}'",
        ]
    )


def projection(r: random.Random, table: str, alias: str = "") -> str:
    a = f"{alias}." if alias else ""
    cols = list(SCHEMAS[table])
    return r.choice(
        ["*", "count(*)", f"{a}id", f"{a}id, {a}{r.choice(cols[1:])}",
         ", ".join(f"{a}{c}" for c in r.sample(cols, 2))]
    )  # fmt: skip


def spec(table: str, *cols: str) -> str:
    return f"{table}({', '.join(cols)})"


# --- Explications ------------------------------------------------------------------------


def expl(r: random.Random, cause: str, **k: str) -> str:
    t = k.get("t", "")
    options = {
        "index_manquant": [
            f"La table {t} est lue en entier pour trouver les lignes où {k.get('c')} correspond. "
            f"Un index {k.get('idx')} permet d'aller directement aux bonnes lignes.",
            f"Aucun index ne couvre le filtre sur {k.get('c')} : PostgreSQL parcourt toute la "
            f"table {t}. Avec l'index {k.get('idx')}, il ne lit que les lignes utiles.",
        ],
        "tri_sans_index": [
            f"Pour trier sur {k.get('c')}, PostgreSQL lit et trie toute la table {t} avant de "
            f"garder quelques lignes. Un index {k.get('idx')} donne les lignes déjà triées.",
        ],
        "fonction_sur_colonne": [
            f"La fonction appliquée à {k.get('c')} empêche d'utiliser un index ordinaire : "
            f"toute la table {t} est lue. Un index sur l'expression {k.get('idx')} règle ce "
            f"problème.",
        ],
        "fonction_date": [
            f"La fonction appliquée à {k.get('c')} empêche d'utiliser un index : toute la table "
            f"{t} est lue. Il vaut mieux réécrire le filtre en intervalle de dates "
            f"({k.get('c')} >= début AND {k.get('c')} < fin).",
        ],
        "cast_empeche_index": [
            f"La conversion de {k.get('c')} empêche d'utiliser un index sur cette colonne. "
            f"Il faut comparer {k.get('c')} directement, avec un intervalle, puis l'index "
            f"{k.get('idx')} peut servir.",
        ],
        "joker_en_tete": [
            f"Le motif LIKE commence par % : un index B-tree sur {k.get('c')} ne peut pas "
            f"servir et toute la table {t} est lue. Aucun index simple ne peut aider ici.",
        ],
        "prefixe": [
            f"La recherche par préfixe sur {k.get('c')} lit toute la table {t}. Un index "
            f"{k.get('idx')} permet de trouver les valeurs qui commencent par ce texte.",
        ],
        "jointure_inefficace": [
            f"La jointure entre {t} et {k.get('t2')} parcourt des tables entières faute "
            f"d'index. Les index {k.get('idx')} permettent de relier les lignes directement.",
            f"Sans index sur les colonnes de jointure, PostgreSQL lit {t} et {k.get('t2')} en "
            f"entier. Avec {k.get('idx')}, il ne lit que les lignes liées.",
        ],
    }
    return r.choice(options[cause])


# --- Modèles de requêtes -----------------------------------------------------------------


@dataclass
class Example:
    cause: str
    sql: str
    tables: dict[str, list[str]]
    indexes: list[str]
    explanation: str

    def text(self) -> tuple[str, str]:
        return (
            build_input(self.cause, self.sql, self.tables),
            build_output(self.indexes, self.explanation),
        )


def _tables(*names: str) -> dict[str, list[str]]:
    return {n: list(SCHEMAS[n]) for n in names}


def _fk_pairs() -> list[tuple[str, str, str]]:
    """(table fille, colonne fk, table mère) pour toutes les clés étrangères connues."""
    out = []
    for t, cols in SCHEMAS.items():
        for c, kind in cols.items():
            if kind.startswith("fk:") and kind[3:] in SCHEMAS:
                out.append((t, c, kind[3:]))
    return out


FILTERABLE = ("fk", "email", "cat", "num", "text", "int", "ts")


def gen_index_manquant(r: random.Random) -> Example:
    t = r.choice(list(SCHEMAS))
    choice = r.random()
    if choice < 0.25:  # égalité
        c = r.choice(cols_of(t, "fk", "email", "cat", "num", "text", "int"))
        where = f"{c} = {value(r, t, c)}"
        cols = [c]
    elif choice < 0.35:  # IN (...)
        c = r.choice(cols_of(t, "fk", "cat", "int", "email"))
        where = f"{c} IN ({', '.join(value(r, t, c) for _ in range(r.randint(2, 4)))})"
        cols = [c]
    elif choice < 0.42:  # OR sur la même colonne
        c = r.choice(cols_of(t, "fk", "email", "text"))
        where = f"{c} = {value(r, t, c)} OR {c} = {value(r, t, c)}"
        cols = [c]
    elif choice < 0.57:  # intervalle
        c = r.choice(cols_of(t, "ts", "num", "int"))
        a, b = value(r, t, c), value(r, t, c)
        where = r.choice([f"{c} > {a}", f"{c} >= {a}", f"{c} < {a}", f"{c} BETWEEN {a} AND {b}"])
        cols = [c]
    elif choice < 0.80:  # deux colonnes : égalité puis 2e condition
        c1 = r.choice(cols_of(t, "fk", "cat", "email"))
        rest = [c for c in cols_of(t, "cat", "ts", "num", "int", "fk") if c != c1]
        if not rest:
            return gen_index_manquant(r)
        c2 = r.choice(rest)
        cond2 = (
            f"{c2} >= {value(r, t, c2)}"
            if SCHEMAS[t][c2] in ("ts", "num", "int")
            else f"{c2} = {value(r, t, c2)}"
        )
        where = f"{c1} = {value(r, t, c1)} AND {cond2}"
        cols = [c1, c2]
    elif choice < 0.92:  # filtre puis tri limité : index (filtre, tri)
        c1 = r.choice(cols_of(t, "fk", "cat"))
        c2 = r.choice([c for c in cols_of(t, "ts", "num", "int") if c != c1] or [c1])
        if c2 == c1:
            return gen_index_manquant(r)
        sql = (
            f"SELECT {projection(r, t)} FROM {t} WHERE {c1} = {value(r, t, c1)} "
            f"ORDER BY {c2}{r.choice(['', ' DESC'])} LIMIT {r.randint(1, 50)}"
        ).replace("SELECT count(*)", "SELECT *")
        idx = spec(t, c1, c2)
        return Example(
            "index_manquant",
            sql,
            _tables(t),
            [idx],
            expl(r, "index_manquant", t=t, c=f"{c1} puis le tri sur {c2}", idx=idx),
        )
    else:  # IN (sous-requête) : l'index utile est dans la sous-requête
        child, fk, parent = r.choice(_fk_pairs())
        c = r.choice(cols_of(child, "num", "ts", "cat", "int"))
        where_sub = (
            f"{c} > {value(r, child, c)}"
            if SCHEMAS[child][c] != "cat"
            else (f"{c} = {value(r, child, c)}")
        )
        sql = (
            f"SELECT {projection(r, parent)} FROM {parent} WHERE id IN "
            f"(SELECT {fk} FROM {child} WHERE {where_sub})"
        )
        idx = spec(child, c)
        return Example(
            "index_manquant",
            sql,
            _tables(parent, child),
            [idx],
            expl(r, "index_manquant", t=child, c=c, idx=idx),
        )
    sql = f"SELECT {projection(r, t)} FROM {t} WHERE {where}"
    idx = spec(t, *cols)
    return Example(
        "index_manquant",
        sql,
        _tables(t),
        [idx],
        expl(r, "index_manquant", t=t, c=" et ".join(cols), idx=idx),
    )


def gen_prefixe(r: random.Random) -> Example:
    t = r.choice([t for t in SCHEMAS if cols_of(t, "email", "text")])
    c = r.choice(cols_of(t, "email", "text"))
    proj = projection(r, t)
    prefix = f"{r.choice(['client', 'Al', 'user', 'No'])}{r.randint(1, 99)}"
    sql = f"SELECT {proj} FROM {t} WHERE {c} LIKE '{prefix}%'"
    idx = spec(t, f"{c} text_pattern_ops")
    return Example("index_manquant", sql, _tables(t), [idx], expl(r, "prefixe", t=t, c=c, idx=idx))


def gen_tri(r: random.Random) -> Example:
    t = r.choice(list(SCHEMAS))
    c = r.choice(cols_of(t, "ts", "num", "int"))
    sql = (
        f"SELECT {projection(r, t).replace('count(*)', '*')} FROM {t} "
        f"ORDER BY {c}{r.choice(['', ' DESC', ' ASC'])} LIMIT {r.randint(1, 100)}"
    )
    idx = spec(t, c)
    return Example(
        "tri_sans_index", sql, _tables(t), [idx], expl(r, "tri_sans_index", t=t, c=c, idx=idx)
    )


def gen_fonction(r: random.Random) -> Example:
    t = r.choice(list(SCHEMAS))
    kind = r.random()
    if kind < 0.45 and cols_of(t, "email", "text"):
        c = r.choice(cols_of(t, "email", "text"))
        f = r.choice(["lower", "upper"])
        v = value(r, t, c)
        v = v.upper() if f == "upper" else v.lower()
        sql = f"SELECT {projection(r, t)} FROM {t} WHERE {f}({c}) = {v}"
        idx = spec(t, f"{f}({c})")
        return Example(
            "fonction_sur_colonne",
            sql,
            _tables(t),
            [idx],
            expl(r, "fonction_sur_colonne", t=t, c=c, idx=idx),
        )
    if kind < 0.75:
        c = r.choice(cols_of(t, "ts"))
        unit = r.choice(["month", "day", "week"])
        cond = r.choice(
            [
                f"date_trunc('{unit}', {c}) = date_trunc('month', now())",
                f"extract({r.choice(['year', 'month'])} FROM {c}) = {r.randint(2020, 2026)}",
                f"date_part('year', {c}) = {r.randint(2020, 2026)}",
            ]
        )
        sql = f"SELECT {projection(r, t)} FROM {t} WHERE {cond}"
        return Example(
            "fonction_sur_colonne", sql, _tables(t), [], expl(r, "fonction_date", t=t, c=c)
        )
    nums = cols_of(t, "num", "int")
    if len(nums) < 2:
        return gen_fonction(r)
    a, b = r.sample(nums, 2)
    op = r.choice(["*", "+"])
    sql = f"SELECT {projection(r, t)} FROM {t} WHERE {a} {op} {b} > {r.randint(100, 5000)}"
    idx = spec(t, f"({a} {op} {b})")
    return Example(
        "fonction_sur_colonne",
        sql,
        _tables(t),
        [idx],
        expl(r, "fonction_sur_colonne", t=t, c=f"{a} {op} {b}", idx=idx),
    )


def gen_cast(r: random.Random) -> Example:
    t = r.choice(list(SCHEMAS))
    if r.random() < 0.7:
        c = r.choice(cols_of(t, "ts"))
        cond = r.choice(
            [
                f"{c}::date = current_date - {r.randint(1, 60)}",
                f"{c}::date = '2025-{r.randint(1, 12):02d}-{r.randint(1, 28):02d}'",
                f"CAST({c} AS date) = current_date",
            ]
        )
    else:
        nums = cols_of(t, "num")
        if not nums:
            return gen_cast(r)
        c = r.choice(nums)
        cond = f"{c}::int = {r.randint(10, 900)}"
    sql = f"SELECT {projection(r, t)} FROM {t} WHERE {cond}"
    idx = spec(t, c)
    return Example(
        "cast_empeche_index",
        sql,
        _tables(t),
        [idx],
        expl(r, "cast_empeche_index", t=t, c=c, idx=idx),
    )


def gen_joker(r: random.Random) -> Example:
    t = r.choice([t for t in SCHEMAS if cols_of(t, "email", "text")])
    c = r.choice(cols_of(t, "email", "text"))
    pat = r.choice(
        [
            f"%{r.randint(1, 9999)}@example.com",
            f"%{r.choice(['ent', 'ora', 'la'])} {r.randint(1, 999)}%",
            f"%{r.randint(1, 99)}",
        ]
    )
    sql = f"SELECT {projection(r, t)} FROM {t} WHERE {c} {r.choice(['LIKE', 'ILIKE'])} '{pat}'"
    return Example("joker_en_tete", sql, _tables(t), [], expl(r, "joker_en_tete", t=t, c=c))


def gen_jointure(r: random.Random) -> Example:
    child, fk, parent = r.choice(_fk_pairs())
    kind = r.random()
    if kind < 0.45:  # parent filtré, jointure vers la fille
        c = r.choice(cols_of(parent, "email", "cat", "text", "ts", "num"))
        cond = (
            f"p.{c} >= {value(r, parent, c)}"
            if SCHEMAS[parent][c] in ("ts", "num")
            else (f"p.{c} = {value(r, parent, c)}")
        )
        sel = r.choice(["p.id, f.id", f"p.{c}, f.id", "f.*", "count(*)"])
        sql = f"SELECT {sel} FROM {parent} p JOIN {child} f ON f.{fk} = p.id WHERE {cond}"
        idx = [spec(parent, c), spec(child, fk)]
    elif kind < 0.7:  # fille filtrée par une colonne du parent (IN sous-requête)
        c = r.choice(cols_of(parent, "fk", "cat", "email") or cols_of(parent, "text"))
        sql = (
            f"SELECT {projection(r, child)} FROM {child} WHERE {fk} IN "
            f"(SELECT id FROM {parent} WHERE {c} = {value(r, parent, c)})"
        )
        idx = [spec(parent, c), spec(child, fk)]
    else:  # NOT EXISTS : la fille est cherchée pour chaque ligne du parent
        sql = (
            f"SELECT p.id FROM {parent} p WHERE NOT EXISTS "
            f"(SELECT 1 FROM {child} f WHERE f.{fk} = p.id) LIMIT {r.randint(10, 200)}"
        )
        idx = [spec(child, fk)]
    return Example(
        "jointure_inefficace",
        sql,
        _tables(parent, child),
        idx,
        expl(r, "jointure_inefficace", t=parent, t2=child, idx=" et ".join(idx)),
    )


GENERATORS = [
    (gen_index_manquant, 0.40), (gen_prefixe, 0.05), (gen_tri, 0.10), (gen_fonction, 0.13),
    (gen_cast, 0.09), (gen_joker, 0.06), (gen_jointure, 0.17),
]  # fmt: skip


# --- Contrôle de fuite : aucune requête de la forme d'une requête de test2 --------------


def shape(sql: str) -> str:
    """Forme d'une requête : minuscules, valeurs remplacées, espaces réduits."""
    s = sql.lower()
    s = re.sub(r"'[^']*'", "'?'", s)
    s = re.sub(r"\b\d+(\.\d+)?\b", "0", s)
    return " ".join(s.split())


def test2_shapes() -> set[str]:
    path = Path(__file__).resolve().parents[2] / "evaluation" / "dataset_test2.json"
    queries = json.loads(path.read_text(encoding="utf-8"))["queries"]
    return {shape(q["sql"]) for q in queries}


def generate(n: int, seed: int = 0) -> tuple[list[Example], int]:
    """Génère n exemples (sans doublon de forme avec test2). Renvoie aussi le nombre retirés."""
    r = random.Random(seed)
    forbidden = test2_shapes()
    funcs, weights = zip(*GENERATORS, strict=True)
    out: list[Example] = []
    removed = 0
    while len(out) < n:
        try:
            ex = r.choices(funcs, weights)[0](r)
        except IndexError:  # table tirée sans colonne du bon type : on retire au sort
            continue
        if shape(ex.sql) in forbidden:
            removed += 1
            continue
        out.append(ex)
    return out, removed


def main() -> None:
    examples, removed = generate(30000)
    out = Path("data/mini_llm")
    out.mkdir(parents=True, exist_ok=True)
    with (out / "train.jsonl").open("w", encoding="utf-8") as f:
        for ex in examples:
            prompt, answer = ex.text()
            f.write(json.dumps({"input": prompt, "output": answer}, ensure_ascii=False) + "\n")
    print(
        f"{len(examples)} exemples écrits dans {out / 'train.jsonl'} ; "
        f"{removed} retirés car de même forme qu'une requête de test2."
    )


if __name__ == "__main__":
    main()
