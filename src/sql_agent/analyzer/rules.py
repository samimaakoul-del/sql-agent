"""F2 - Règles de diagnostic appliquées à un plan EXPLAIN (format JSON).

Fonctions pures : elles ne touchent pas à la base, donc faciles à tester.
"""

import re
from collections.abc import Iterator
from typing import Any

from sql_agent.analyzer.models import Finding, IndexCandidate, TableInfo

LARGE_TABLE_ROWS = 10_000  # en dessous, un parcours complet est normal

# Ordre de priorité pour choisir la cause principale
PRIORITY = [
    "cast_empeche_index",
    "fonction_sur_colonne",
    "joker_en_tete",
    "jointure_inefficace",
    "tri_sans_index",
    "index_manquant",
]

# Causes dont le remède est un index : si la mesure HypoPG ne retient aucun index,
# le diagnostic n'est pas confirmé (voir confirmed_cause).
INDEX_CAUSES = frozenset({"index_manquant", "jointure_inefficace", "tri_sans_index"})

_COL = r"(?:\w+\.)?(\w+)"  # colonne, éventuellement préfixée par un alias
_CAST = re.compile(rf"\(\s*{_COL}\s*\)::(\w+)")
_FUNC = re.compile(rf"\b(lower|upper|date_trunc|coalesce|trim|abs)\(\s*{_COL}\s*\)", re.I)
# Fonction à plusieurs arguments, ex. date_trunc('month'::text, created_at), EXTRACT(year FROM x)
_FUNC_ANY = re.compile(r"\b(\w+)\(([^()]*)\)")
# Calcul entre deux colonnes, ex. (unit_price * (quantity)::numeric)
_ARITH = re.compile(rf"\(?{_COL}\)?(?:::\w+)?\s*([*/+-])\s*\(?{_COL}\)?(?:::\w+)?")
_ARITH_OPS = set("*/+-")
_LIKE = re.compile(rf"{_COL}\s*~~\*?\s*('(?:[^']|'')*'|\$\d+)")
_EQ = re.compile(rf"\(\s*{_COL}\s*=\s*")
_RANGE = re.compile(rf"\(\s*{_COL}\s*(?:>=|<=|>|<)\s*")
_JOIN = re.compile(r"\(\s*(\w+)\.(\w+)\s*=\s*(\w+)\.(\w+)\s*\)")

Node = dict[str, Any]


def walk(node: Node, parents: tuple[Node, ...] = ()) -> Iterator[tuple[Node, tuple[Node, ...]]]:
    """Parcourt l'arbre du plan : (nœud, ancêtres)."""
    yield node, parents
    for child in node.get("Plans", []):
        yield from walk(child, (*parents, node))


def relations(plan: Node) -> dict[str, str]:
    """Alias -> nom de table, pour tous les parcours de table du plan."""
    return {
        str(n.get("Alias") or n["Relation Name"]): str(n["Relation Name"])
        for n, _ in walk(plan)
        if "Relation Name" in n
    }


def _fmt(rows: float) -> str:
    """1000000 -> '1 000 000'."""
    return f"{int(rows):,}".replace(",", " ")


def _is_large(table: str, tables: dict[str, TableInfo]) -> bool:
    info = tables.get(table)
    return info is not None and info.rows >= LARGE_TABLE_ROWS


def _not_indexed(table: str, column: str, tables: dict[str, TableInfo]) -> bool:
    info = tables.get(table)
    return info is not None and column not in info.indexed_leading_columns


def _scan_below(node: Node) -> Node | None:
    """Premier parcours de table sous un nœud (en traversant Gather, Hash, Sort...)."""
    for n, _ in walk(node):
        if "Relation Name" in n:
            return n
    return None


def _in_arithmetic(text: str, start: int, end: int) -> bool:
    """Le motif trouvé fait-il partie d'un calcul (opérateur juste avant ou juste après) ?"""
    before, after = text[:start].rstrip(), text[end:].lstrip()
    return bool(before and before[-1] in _ARITH_OPS) or bool(after and after[0] in _ARITH_OPS)


def _strip_quoted(text: str) -> str:
    """Retire les constantes entre apostrophes (pour ne pas y chercher des colonnes)."""
    return re.sub(r"'(?:[^']|'')*'(?:::\w+)?", "''", text)


def _filter_findings(scan: Node, table: str, tables: dict[str, TableInfo]) -> list[Finding]:
    """Règles sur le filtre (WHERE) d'un parcours complet de grande table."""
    filt: str = scan.get("Filter", "")
    if not filt:
        return []
    columns = tables[table].columns

    # Une conversion ajoutée par PostgreSQL dans un calcul (ex. « (quantity)::numeric » dans
    # « unit_price * (quantity)::numeric ») n'est pas une conversion écrite par le développeur.
    cast = next((m for m in _CAST.finditer(filt) if not _in_arithmetic(filt, *m.span())), None)
    if (m := cast) and m.group(1) in columns:
        col, typ = m.group(1), m.group(2)
        return [
            Finding(
                "cast_empeche_index",
                table,
                f"La colonne {col} est convertie en {typ} (« {col}::{typ} ») : PostgreSQL doit "
                f"convertir chaque ligne et ne peut pas utiliser d'index sur {col}. "
                f"Réécrire la condition en intervalle sur {col}.",
                IndexCandidate(table, (col,)),
            )
        ]

    if (m := _FUNC.search(filt)) and m.group(2) in columns:
        func, col = m.group(1).lower(), m.group(2)
        return [
            Finding(
                "fonction_sur_colonne",
                table,
                f"La fonction {func}() est appliquée à la colonne {col} : un index classique "
                f"sur {col} est inutilisable. Il faut un index sur l'expression {func}({col}).",
                IndexCandidate(table, (f"{func}({col})",)),
            )
        ]

    arith = next(
        (
            m
            for m in _ARITH.finditer(_strip_quoted(filt))
            if m.group(1) in columns and m.group(3) in columns
        ),
        None,
    )
    if arith:
        a, op, b = arith.group(1), arith.group(2), arith.group(3)
        return [
            Finding(
                "fonction_sur_colonne",
                table,
                f"La condition porte sur un calcul entre colonnes ({a} {op} {b}) : un index sur "
                f"{a} ou sur {b} est inutilisable. Il faut un index sur l'expression "
                f"({a} {op} {b}).",
                IndexCandidate(table, (f"({a} {op} {b})",)),
            )
        ]

    for m in _FUNC_ANY.finditer(_strip_quoted(filt)):
        func, args = m.group(1), m.group(2)
        used = [c for c in re.findall(r"\b\w+\b", args) if c in columns]
        if used and func.lower() not in {"any", "all"}:
            col = used[0]
            return [
                Finding(
                    "fonction_sur_colonne",
                    table,
                    f"La fonction {func.lower()}() est appliquée à la colonne {col} : un index "
                    f"sur {col} est inutilisable, et un index sur l'expression n'est pas "
                    f"toujours possible (fonction non immuable sur timestamptz). Réécrire la "
                    f"condition directement sur {col}, par exemple en intervalle "
                    f"« {col} >= début AND {col} < fin ».",
                    None,
                )
            ]

    if (m := _LIKE.search(filt)) and m.group(1) in columns:
        col, pattern = m.group(1), m.group(2)
        if pattern.startswith("'") and not pattern.startswith("'%") and "%" in pattern:
            if _not_indexed(table, col, tables):
                return [
                    Finding(
                        "index_manquant",
                        table,
                        f"Recherche par début de texte sur {col} (LIKE {pattern}) : un index "
                        f"B-tree peut aider, mais seulement avec la classe d'opérateurs "
                        f"text_pattern_ops (la collation de la base n'est pas « C »).",
                        IndexCandidate(table, (f"{col} text_pattern_ops",)),
                    )
                ]
        if pattern.startswith("'%") or pattern.startswith("$"):
            precision = (
                "Le motif commence par « % »"
                if pattern.startswith("'%")
                else "Si le motif commence par « % »"
            )
            return [
                Finding(
                    "joker_en_tete",
                    table,
                    f"{precision} : un index B-tree sur {col} ne peut pas aider (il trie par "
                    f"début de texte). Solutions : éviter le joker en tête, ou un index "
                    f"trigramme (extension pg_trgm).",
                    None,
                )
            ]

    eq = [c for c in _EQ.findall(filt) if c in columns]
    rng = [c for c in _RANGE.findall(filt) if c in columns and c not in eq]
    cols = tuple(dict.fromkeys(eq + rng))[:3]  # égalités d'abord, puis intervalles
    if cols and _not_indexed(table, cols[0], tables):
        return [
            Finding(
                "index_manquant",
                table,
                f"Parcours complet de {table} (~{_fmt(tables[table].rows)} lignes) pour "
                f"filtrer sur {', '.join(cols)} : aucun index ne permet d'aller directement "
                f"aux lignes utiles.",
                IndexCandidate(table, cols),
            )
        ]
    return []


def diagnose(plan: Node, tables: dict[str, TableInfo]) -> list[Finding]:
    """Applique toutes les règles et renvoie les problèmes trouvés."""
    aliases = relations(plan)
    findings: list[Finding] = []
    filtered_sorts: dict[str, str] = {}  # table -> 1re clé de tri, quand le parcours filtre

    for node, parents in walk(plan):
        ntype = node["Node Type"]

        # 1. Parcours complet d'une grande table avec un filtre
        if ntype == "Seq Scan" and _is_large(node["Relation Name"], tables):
            findings += _filter_findings(node, node["Relation Name"], tables)

        # 2. Tri d'une grande table pour n'en garder que quelques lignes (ORDER BY ... LIMIT)
        if ntype in ("Sort", "Incremental Sort") and any(
            p["Node Type"] == "Limit" for p in parents
        ):
            scan = _scan_below(node)
            is_full_scan = scan is not None and scan["Node Type"] == "Seq Scan"
            if scan and is_full_scan and _is_large(scan["Relation Name"], tables):
                table = scan["Relation Name"]
                keys = [re.sub(r"^\w+\.|\s+(ASC|DESC).*$", "", k) for k in node.get("Sort Key", [])]
                keys = [k for k in keys if k in tables[table].columns]
                if keys and scan.get("Filter"):
                    # Le vrai problème est le filtre (WHERE ... ORDER BY ... LIMIT) : la règle
                    # « index manquant » s'en charge, et l'index proposera aussi le tri.
                    filtered_sorts[table] = keys[0]
                elif keys and _not_indexed(table, keys[0], tables):
                    findings.append(
                        Finding(
                            "tri_sans_index",
                            table,
                            f"Pour renvoyer quelques lignes triées par {', '.join(keys)}, "
                            f"PostgreSQL lit et trie toute la table {table}. Un index sur "
                            f"{', '.join(keys)} fournit les lignes déjà triées "
                            f"(il peut être lu dans les deux sens, ASC ou DESC).",
                            IndexCandidate(table, tuple(keys)),
                        )
                    )

        # 3. Jointure où un côté est une grande table lue en entier
        cond = node.get("Hash Cond") or node.get("Merge Cond") or node.get("Join Filter")
        if cond and (m := _JOIN.search(cond)):
            for alias, col in ((m.group(1), m.group(2)), (m.group(3), m.group(4))):
                table = aliases.get(alias)
                if not table or not _is_large(table, tables):
                    continue
                side = next(
                    (
                        n
                        for n, _ in walk(node)
                        if n.get("Alias") == alias and n["Node Type"] == "Seq Scan"
                    ),
                    None,
                )
                if side and not side.get("Filter") and _not_indexed(table, col, tables):
                    findings.append(
                        Finding(
                            "jointure_inefficace",
                            table,
                            f"Jointure sur {table}.{col} sans index : toute la table {table} "
                            f"est lue pour retrouver les lignes correspondantes. Un index sur "
                            f"{table}({col}) permettrait d'aller les chercher directement.",
                            IndexCandidate(table, (col,)),
                        )
                    )
    return [_with_sort_key(f, filtered_sorts, plan) for f in findings]


def _with_sort_key(f: Finding, filtered_sorts: dict[str, str], plan: Node) -> Finding:
    """Filtre d'égalité + tri : l'index (filtre, tri) évite aussi le tri."""
    if f.rule != "index_manquant" or f.table not in filtered_sorts or f.candidate is None:
        return f
    key = filtered_sorts[f.table]
    cols = f.candidate.columns
    eq_cols = {
        c
        for n, _ in walk(plan)
        if n.get("Relation Name") == f.table
        for c in _EQ.findall(n.get("Filter", ""))
    }
    if key in cols or len(cols) >= 3 or not set(cols) <= eq_cols:
        return f
    return Finding(
        f.rule,
        f.table,
        f"{f.message} Comme la requête trie ensuite par {key}, un index ({', '.join(cols)}, "
        f"{key}) fournit directement les lignes filtrées et déjà triées.",
        IndexCandidate(f.table, (*cols, key)),
    )


def primary_cause(findings: list[Finding]) -> str | None:
    """Cause principale = règle la plus prioritaire parmi celles déclenchées."""
    rules = {f.rule for f in findings}
    return next((r for r in PRIORITY if r in rules), None)


def confirmed_cause(cause: str | None, index_accepted: bool) -> str | None:
    """Cause confirmée par la mesure.

    Si la cause annoncée se corrige par un index, mais qu'aucun index n'est retenu par
    HypoPG, le diagnostic n'est pas confirmé : on n'annonce pas de problème (« aucun index
    utile »). Les autres causes (fonction, conversion, joker) restent : elles demandent une
    réécriture, pas un index.
    """
    if cause in INDEX_CAUSES and not index_accepted:
        return None
    return cause


def candidates(findings: list[Finding]) -> list[IndexCandidate]:
    """Index candidats, sans doublon, dans l'ordre des problèmes trouvés."""
    return list(dict.fromkeys(f.candidate for f in findings if f.candidate))
