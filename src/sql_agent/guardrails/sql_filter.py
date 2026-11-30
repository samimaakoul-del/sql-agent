"""F6 - Filtre SQL : seule une requête de lecture, sans danger, passe à l'analyse.

C'est la première barrière. La deuxième est dans PostgreSQL : le rôle agent_ro
est en lecture seule, avec un délai maximal de 30 s par requête.
"""

import re


class GuardrailError(Exception):
    """Requête refusée par un garde-fou ; le message est destiné à l'utilisateur."""


# Commentaires SQL : « -- jusqu'à la fin de la ligne » et « /* ... */ ».
_COMMENT = re.compile(r"--[^\n]*|/\*.*?\*/", re.S)

# Textes entre apostrophes : 'into', 'delete'… ne sont pas des commandes.
_QUOTED = re.compile(r"'(?:[^']|'')*'")

# Commandes qui modifient la base ou les droits.
_WRITE = re.compile(
    r"\b(insert|update|delete|merge|drop|alter|create|truncate|grant|revoke|copy|vacuum|"
    r"reindex|cluster|call|do|set|reset|lock|comment)\b",
    re.I,
)

# Fonctions dangereuses : attente, lecture de fichiers du serveur, sortie vers l'extérieur.
_DANGEROUS_FUNCTIONS = re.compile(
    r"\b(pg_sleep\w*|pg_read_file|pg_read_binary_file|pg_ls_dir|pg_stat_file|lo_import|"
    r"lo_export|dblink\w*|pg_terminate_backend|pg_cancel_backend|set_config|"
    r"pg_reload_conf)\s*\(",
    re.I,
)

# SELECT ... INTO nouvelle_table : crée une table.
_SELECT_INTO = re.compile(r"\binto\b", re.I)


def check_query(sql: str) -> str:
    """Contrôle la requête et renvoie sa version sans commentaires.

    Lève GuardrailError si la requête est refusée.
    """
    comments = " ".join(_COMMENT.findall(sql))
    if _WRITE.search(comments):
        raise GuardrailError(
            "Commande d'écriture cachée dans un commentaire : requête refusée par sécurité."
        )

    cleaned = _COMMENT.sub(" ", sql).strip().rstrip(";").strip()
    if not cleaned:
        raise GuardrailError("Requête vide.")

    code = _QUOTED.sub("''", cleaned)  # on ignore le contenu des textes
    if ";" in code:
        raise GuardrailError("Une seule requête à la fois (point-virgule interdit au milieu).")
    if not re.match(r"(?i)^(select|with)\b", code):
        raise GuardrailError("Seules les requêtes de lecture (SELECT / WITH) sont analysées.")
    if found := _WRITE.search(code):
        raise GuardrailError(f"Commande d'écriture interdite : {found.group(1).upper()}.")
    if found := _DANGEROUS_FUNCTIONS.search(code):
        raise GuardrailError(f"Fonction interdite : {found.group(1)}().")
    if _SELECT_INTO.search(code):
        raise GuardrailError("SELECT ... INTO est interdit : il crée une nouvelle table.")
    return cleaned
```
