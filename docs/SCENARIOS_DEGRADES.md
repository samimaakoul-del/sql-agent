# Scénarios dégradés (étape 2.7)

Principe : quand une pièce manque, l'agent **le dit clairement**, continue à rendre le service
qui reste possible, et **ne modifie jamais rien**. L'API ne renvoie jamais d'erreur 500 brute.

État des composants à tout moment : `GET /status` (toujours HTTP 200), affiché aussi dans la
barre latérale de l'interface.

| `mode` | Base | LLM | Ce qui fonctionne |
|---|---|---|---|
| `complet` | ✅ | ✅ | tout |
| `dégradé` | ✅ | ❌ | collecte F1, diagnostic par règles F2, validation HypoPG F5 ; pas d'explication par le LLM |
| `indisponible` | ❌ | – | rien ne peut être analysé ; l'API et l'interface expliquent quoi faire |

## Résultats mesurés (29/11/2026, stack Docker sur le PC d'Ahmed Sami)

| Scénario | Comment il a été provoqué | Réponse de l'agent | Temps |
|---|---|---|---|
| Tout fonctionne | stack normale | `/status` → `complet` | 0,08 s |
| SQL qui n'est pas une lecture | `SELEC * FROM orders` | HTTP 422 « Seules les requêtes de lecture (SELECT / WITH) sont analysées. » — la base n'est pas appelée | 0,14 s |
| SQL invalide | `SELECT * FROM table_inexistante` | HTTP 422 « PostgreSQL ne peut pas planifier cette requête : relation "table_inexistante" does not exist. » | 0,02 s |
| Base coupée | `docker compose stop db` | `/health` 200 (l'API vit) ; `/status` → `indisponible` ; `/slow-queries`, `/analyze`, `/validate` → HTTP 503 « Base de données injoignable. Vérifiez que le service « db » est démarré. » ; l'interface affiche le même conseil | ≈ 3,9 s |
| Base redémarrée | `docker compose start db` | base prête en 7 s ; `/status` → `complet` et `/analyze` répond, **sans redémarrer l'API** | 0,04 s |
| LLM coupé | API lancée avec `OLLAMA_URL` vers un port fermé | `/status` → `dégradé` ; `/validate` fonctionne normalement (cause `index_manquant`, index recommandé, gain 99,7 %) | 2,4 s (`/status`), 0,05 s (`/validate`) |
| Connexion perdue pendant une requête | test automatique (connexion qui casse) | HTTP 503 « Connexion à la base perdue pendant l'opération… » au lieu d'un 500 | – |
| Requête trop longue | test automatique (`statement_timeout` de 30 s) | HTTP 504 « La base n'a pas répondu dans le délai de 30 s : opération abandonnée, rien n'a été modifié. » | – |

Tests automatiques : `tests/test_degrade.py` (15 cas).

## Limites connues

- Base coupée : environ 4 s avant le message, le temps que la résolution du nom `db` échoue
  dans Docker. Acceptable pour un outil de diagnostic, mais visible à la démo.
- `/status` interroge Ollama avec un délai de 2 s : si Ollama est coupé, l'affichage de l'état
  prend ~2 s de plus.
- Le repli du LLM vers les explications des règles (quand Ollama est coupé pendant une analyse)
  sera branché avec F3/F4 : le module LLM devra utiliser `check_llm()` et, en cas d'échec, renvoyer
  les messages des règles (`Finding.message`), qui sont déjà rédigés en français.
- Le scénario 504 n'a pas été provoqué sur la vraie base : `EXPLAIN` sans `ANALYZE` ne dépasse
  jamais 30 s sur nos requêtes. Il est couvert par un test automatique.
