"""F6 - Journal d'audit : chaque action de l'agent est écrite, une ligne JSON par action.

Format JSON Lines : facile à lire par un humain, à filtrer et à recharger.
"""

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from sql_agent.config import settings


def log_event(action: str, sql: str, decision: str, detail: str = "") -> None:
    """Ajoute une ligne au journal.

    action   : « analyse », « validation »…
    decision : « acceptée » ou « refusée »
    """
    entry = {
        "date": datetime.now(UTC).isoformat(timespec="seconds"),
        "action": action,
        "decision": decision,
        "sql": sql,
        "detail": detail,
    }
    path = Path(settings.audit_log)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(entry, ensure_ascii=False) + "\n")


def read_events(limit: int = 50) -> list[dict[str, Any]]:
    """Les `limit` dernières actions, la plus récente en premier."""
    path = Path(settings.audit_log)
    if not path.exists():
        return []
    lines = path.read_text(encoding="utf-8").splitlines()
    return [json.loads(line) for line in reversed(lines[-limit:])]
