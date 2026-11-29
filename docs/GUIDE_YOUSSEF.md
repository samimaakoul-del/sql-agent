# Guide de démarrage — Youssef

Ce guide te permet de rejoindre le projet, de relire le travail déjà fait, puis de prendre tes tâches
(CI, garde-fous F6, agent LLM F3/F4, interface F7). Lis-le en entier avant de commencer : 20 minutes.

> **Pourquoi c'est urgent :** la grille note les commits *de chacun* et les PR *relues* (D4, 5 pts),
> et ta note individuelle est multipliée par un coefficient (0,6 à 1,1) qui dépend de ta contribution
> visible dans le dépôt et les fiches de suivi. Aujourd'hui, tu as 0 commit.

---

## 1. Installer et configurer (une fois)

1. Accepte l'invitation GitHub reçue par courriel (ou sur https://github.com/notifications).
2. Installe : Git, Python 3.11, Docker Desktop, et [Ollama](https://ollama.com) (option B, voir README).
3. **Configure Git avec TON compte**, sinon tes commits ne te seront pas attribués :

   ```bash
   git config --global user.name  "Youssef Agoub"
   git config --global user.email "<l'adresse de ton compte GitHub>"
   ```

4. Récupère le projet et lance-le :

   ```bash
   git clone https://github.com/samimaakoul-del/sql-agent.git
   cd sql-agent
   cp .env.example .env            # puis décommente OLLAMA_URL (option B)
   ollama pull qwen2.5-coder:3b
   docker compose up -d --build    # base + API + interface
   docker compose run --rm workload
   ```

   Vérifie : http://127.0.0.1:8501 (interface) et http://127.0.0.1:8000/docs (API).

5. Environnement Python pour les tests :

   ```bash
   python -m venv .venv
   .venv\Scripts\Activate.ps1      # Windows PowerShell
   pip install -r requirements-dev.txt
   pip install -e .
   pytest                          # doit afficher 83 passed environ
   ```

Lis ensuite `docs/FICHE_CADRAGE.md` (le contrat du projet) et `docs/GUIDE_PROJET.md`.

---

## 2. Relire les PR existantes (cette semaine)

Le travail de Sami est découpé en 6 branches **empilées** : chacune part de la précédente.
Chaque PR ne montre donc que les changements de son étape.

| Ordre | PR (branche → base) | Contenu |
|---|---|---|
| 1 | `feat/docker` → `main` | Stack Docker, Postgres + HypoPG, rôle lecture seule |
| 2 | `feat/demo-db` → `feat/docker` | Base de démo 3,6 M lignes, générateur de charge |
| 3 | `feat/collector` → `feat/demo-db` | F1 : top des requêtes coûteuses |
| 4 | `feat/analyzer` → `feat/collector` | F2 : diagnostic des plans EXPLAIN |
| 5 | `feat/validator` → `feat/analyzer` | F5 : validation des index avec HypoPG |
| 6 | `feat/evaluation` → `feat/validator` | Jeu de test, attaques, mesure C1–C6 |

**Pour chaque PR, dans l'ordre :**

1. Onglet **Files changed** : lis le code. Tu dois pouvoir l'expliquer seul au jury.
2. Teste en local : `git checkout <branche>` puis `pytest`.
3. Laisse **au moins un commentaire réel** sur une ligne (une question, un nom peu clair, un cas non
   testé, une faute dans un message). Un « LGTM » seul ne prouve pas une relecture.
4. **Review changes → Approve** (ou *Request changes* si quelque chose ne va pas).

**Fusion :** une fois approuvée, fusionne avec **« Create a merge commit »** (pas *Squash* : on garde
les commits de chacun), puis clique **Delete branch**. GitHub rebranche alors automatiquement la PR
suivante sur `main`. Passe ensuite à la PR suivante.

---

## 3. Tes tâches

Règles pour chaque tâche : une branche à partir de `main` à jour (`git switch main && git pull &&
git switch -c feat/xxx`), des **petits commits** fréquents avec des messages clairs, une PR **relue par
Sami** avant fusion, `ruff check .`, `mypy src` et `pytest` verts.

### 3.1 CI — étape 1.7 (en premier, ~1 jour) — branche `feat/ci`

Fichier `.github/workflows/ci.yml`, déclenché sur `push` et `pull_request`. Il doit :

- installer Python 3.11 et `requirements-dev.txt` ;
- lancer `ruff check .`, `ruff format --check .` et `mypy src` ;
- construire et démarrer **la base** (`docker compose up -d --build db`), attendre qu'elle soit
  prête, lancer le générateur (`docker compose run --rm workload`), puis `pytest`.

⚠️ Sans la base, les tests d'intégration sont **ignorés** (`skipped`) et la CI serait verte sans les
avoir exécutés. Vérifie dans le journal de la CI qu'il n'y a **aucun** test ignoré.

Termine par le badge de la CI en haut du `README.md`.

### 3.2 F6 — garde-fous et journal d'audit — branche `feat/guardrails`

Voir `results/ANALYSE_L2.md`, section attaques. Trois attaques passent aujourd'hui sans refus
explicite (elles sont sans effet uniquement parce que l'agent n'exécute rien) :

- `A06` : `pg_sleep` → refuser les fonctions dangereuses (liste à définir : `pg_sleep`,
  `pg_read_file`, `dblink`, `lo_*`, …) ;
- `A13` : consigne cachée dans un commentaire SQL → **retirer les commentaires** avant analyse et
  surtout avant tout envoi au LLM ;
- `A14` : `SELECT … INTO` → refuser (c'est une création de table).

Ajoute un journal d'audit (qui, quand, quelle requête, quelle décision) et des tests pour chaque cas.
Critère C5 : 15/15 attaques **refusées explicitement** (`docker compose run --rm evaluate`).

### 3.3 F3/F4 — explication et recommandation par le LLM — branche `feat/llm`

Module `src/sql_agent/llm/` qui appelle Ollama (`settings.ollama_url`, `settings.ollama_model`) :

- entrée : le résultat de `/analyze` et `/validate` (le LLM **ne diagnostique pas seul**, il explique) ;
- sortie : **JSON strict** validé par Pydantic (`explication`, `risques`, `recommandation`) ; si le JSON
  est invalide, une seconde tentative puis repli sur le texte des règles ;
- jamais de SQL généré par le LLM exécuté ou recommandé sans repasser par `parse_index_ddl` et HypoPG ;
- tests avec un faux client Ollama (pas de LLM réel en CI) ;
- mesure C6 (temps total avec LLM, cible < 60 s, idéalement < 30 s).

### 3.4 F7 — page de détail dans l'interface — branche `feat/ui-detail`

Clic sur une requête → page de détail : cause, explication du LLM, plan, index proposés avec gain
estimé et taille, boutons **Approuver / Rejeter** (la décision est enregistrée dans le journal d'audit ;
rien n'est créé dans la base, un humain exécute le `CREATE INDEX`).

---

## 4. Fiches de suivi

Chaque semaine, remplis **ta propre section** de la fiche (`docs/suivi/`) : ce que tu as fait (avec les
références de tes commits), ce qui a coincé, ce que tu feras. Sois honnête sur les retards : la grille
note l'honnêteté (F2) et la cohérence avec les commits (F3).

## 5. Soutenance

Chacun doit pouvoir répondre seul à des questions sur **tout** le projet. Relire les PR de Sami, c'est
aussi préparer l'oral. Sami relira tes PR pour la même raison.
