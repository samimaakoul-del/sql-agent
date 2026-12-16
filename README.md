# SQL Agent – agent d'optimisation PostgreSQL

[![CI](https://github.com/samimaakoul-del/sql-agent/actions/workflows/ci.yml/badge.svg)](https://github.com/samimaakoul-del/sql-agent/actions/workflows/ci.yml)

Projet n°11 – un agent qui aide les développeurs et les DBA à **repérer, expliquer et corriger les
requêtes SQL lentes, sans risquer d'abîmer la base de production**.

L'agent lit les statistiques de PostgreSQL, trouve les requêtes les plus coûteuses, diagnostique la
cause à partir du plan `EXPLAIN`, propose des index et **les teste sans les créer** (index
hypothétiques HypoPG). Il ne modifie jamais la base : toute création d'index reste une
recommandation qu'un humain doit valider.

Documents de référence : **[compte rendu (PDF, 5 pages)](docs/compte_rendu/COMPTE_RENDU.pdf)** ·
**[diapositives](docs/soutenance/DIAPOSITIVES.pdf)** ([notes d'orateur](docs/soutenance/NOTES_ORATEUR.md)) ·
[fiche de cadrage](docs/FICHE_CADRAGE.md) ·
[feuille de route](docs/FEUILLE_DE_ROUTE.md) · [résultats L3](results/resultats_L3.md) ·
[analyse L3](results/ANALYSE_L3.md) · [scénarios dégradés](docs/SCENARIOS_DEGRADES.md)

## Équipe

| Membre | Responsabilités |
|---|---|
| Ahmed Sami Maakoul | Base de démo, collecteur (F1), analyseur EXPLAIN (F2), validateur HypoPG (F5), évaluation C1–C6, scénarios dégradés |
| Youssef Agoub | Garde-fous + journal d'audit (F6), intégration continue, agent LLM (F3/F4), interface (F7) |

## État d'avancement

| # | Fonction | État |
|---|---|---|
| F1 | Top des requêtes coûteuses (`pg_stat_statements`) | ✅ fait |
| F2 | Diagnostic du plan `EXPLAIN` par règles | ✅ fait |
| F3 | Explication en français par le LLM (Ollama) | ✅ fait (`POST /explain`) |
| F4 | Proposition d'index / de réécriture par le LLM | ✅ fait (index contrôlés puis mesurés avec HypoPG) |
| F5 | Validation des index avec HypoPG (gain ≥ 30 %) | ✅ fait |
| F6 | Garde-fous + journal d'audit | ✅ fait (filtre SQL, lecture seule, journal consultable sur `/audit`) |
| F7 | Interface : détail + Approuver / Rejeter | ✅ analyse complète, décision humaine notée au journal (rien n'est créé) |
| – | Scénarios dégradés (base coupée, LLM coupé, délai, SQL invalide) | ✅ fait |
| – | Évaluation automatique C1–C6 | ✅ fait |
| – | Intégration continue (lint, typage, tests sur la vraie base) | ✅ fait |

## Architecture

```mermaid
flowchart LR
    U([Développeur / DBA]) -->|navigateur| UI[Interface<br/>Streamlit :8501]
    UI -->|HTTP| API

    subgraph API[API FastAPI :8000 – l'agent]
        direction TB
        GF[Garde-fous F6<br/>filtre SQL + journal d'audit]
        COL[Collecteur F1]
        ANA[Analyseur F2<br/>EXPLAIN GENERIC_PLAN + règles]
        LLM[Agent LLM F3/F4]
        VAL[Validateur F5<br/>index hypothétiques]
        GF --> ANA --> LLM --> VAL
    end

    COL -->|lecture seule<br/>rôle agent_ro| DB[(PostgreSQL 16<br/>pg_stat_statements<br/>HypoPG<br/>base de démo 3,6 M lignes)]
    ANA -->|EXPLAIN, n'exécute rien| DB
    VAL -->|hypopg_create_index<br/>puis EXPLAIN| DB
    LLM -->|HTTP| OL[Ollama<br/>qwen2.5-coder:3b]
    VAL -->|recommandation<br/>à valider par un humain| UI
```

**Parcours d'une requête :**

1. `GET /slow-queries` lit `pg_stat_statements` et renvoie le top N (temps total ou temps moyen).
2. `POST /analyze` passe d'abord la requête au **filtre** (F6) : une seule requête de lecture,
   sans commande d'écriture ni fonction dangereuse (`pg_sleep`, `pg_read_file`…), commentaires
   retirés. Elle lance ensuite
   `EXPLAIN (GENERIC_PLAN, FORMAT JSON)` : PostgreSQL calcule le plan **sans exécuter** la requête.
   Les règles repèrent la cause (index manquant, jointure inefficace, tri sans index, fonction ou
   conversion sur une colonne, `LIKE '%…'`) et proposent des index candidats.
3. `POST /explain` (F3/F4) : si les règles voient un problème, le **LLM** reçoit la requête, le
   diagnostic et le schéma réel des tables. Il explique la cause en français et propose des index
   ou une réécriture. Ses index sont **contrôlés** (table et colonnes réelles, forme
   `CREATE INDEX` uniquement), puis mesurés avec ceux des règles à l'étape suivante. Sa
   réécriture est affichée, jamais exécutée. Si Ollama est coupé ou répond mal (une nouvelle
   tentative), l'explication vient des règles (mode dégradé).
4. `POST /validate` crée chaque index **hypothétique** avec HypoPG (il n'existe que pour la
   session), relance `EXPLAIN` et compare le coût avant / après. Un index n'est retenu que si le
   gain atteint **30 %**. Si la requête peut être réécrite, la version réécrite est testée aussi.
5. La réponse est une **recommandation** (« Créer : … gain estimé 99,7 %, ~29 Mo. À faire valider
   par un humain ») : rien n'est créé dans la base.

**Pourquoi la base ne peut pas être abîmée (défense en profondeur) :**

1. **Filtre SQL** (`guardrails/sql_filter.py`) : toute requête qui n'est pas une lecture simple
   est refusée (HTTP 422) avant d'atteindre la base.
2. **Rôle lecture seule** : l'API se connecte avec `agent_ro`, qui n'a que des droits de lecture
   dans PostgreSQL. Chaque connexion force en plus `default_transaction_read_only=on` et un délai
   maximal de 30 s par requête (`statement_timeout`). Même si le filtre laissait passer une
   commande dangereuse, PostgreSQL la refuserait.
3. **Journal d'audit** (`guardrails/audit.py`) : chaque analyse, validation et refus est écrit
   (une ligne JSON par action, volume Docker `audit`) et se consulte sur `GET /audit`.

## Lancer l'application (Docker, une commande)

Prérequis : Docker Desktop (ou Docker Engine + Compose v2).

**Sous Windows, le plus simple : double-cliquer sur `lancer.bat`.** Le script :
1. vérifie que Docker est installé, et démarre Docker Desktop s'il n'est pas lancé ;
2. choisit tout seul l'option B si Ollama est installé sur le PC (il télécharge le modèle s'il
   manque), sinon l'option A ;
3. lance les services, puis génère le trafic de démo si le top des requêtes est vide ;
4. précharge le modèle (environ 1 minute), pour que la première analyse soit rapide ;
5. ouvre l'interface dans le navigateur.

Pour tout arrêter : `lancer.bat -Arreter`. Sans préchargement : `lancer.bat -SansPrechauffage`.

> Installer Docker Desktop : https://www.docker.com/products/docker-desktop/ (garder
> « Use WSL 2 », redémarrer si demandé, ouvrir Docker Desktop une première fois). Si la commande
> `docker` n'est pas reconnue juste après l'installation, il faut fermer et rouvrir PowerShell
> (ou fermer **complètement** VS Code si on utilise son terminal), et ne pas utiliser le Docker
> d'Ubuntu/WSL.

Les commandes ci-dessous font la même chose à la main (et marchent aussi sous Linux et macOS).

**Option A – tout dans Docker** (machine avec ≥ 6 Go de RAM alloués à Docker) :

```bash
docker compose --profile ollama up -d --build
```

**Option B – Ollama déjà installé sur le PC** (recommandé si peu de RAM) :

```bash
copy .env.example .env          # puis décommenter la ligne OLLAMA_URL=http://host.docker.internal:11434
ollama pull qwen2.5-coder:3b
docker compose up -d --build
```

Puis générer le trafic de démo (requêtes lentes) :

```bash
docker compose run --rm workload
```

Et ouvrir :
- Interface : http://localhost:8501
- API (documentation interactive) : http://localhost:8000/docs

Le premier lancement télécharge les images et le modèle (~2 Go) et charge la base de démo
(~40 s) : compter 5 à 15 minutes.

| Service | Rôle | Port PC |
|---|---|---|
| `db` | PostgreSQL 16 + pg_stat_statements + HypoPG (base de démo) | 5433 |
| `api` | L'agent (FastAPI), connecté avec le rôle **lecture seule** `agent_ro` | 8000 |
| `ui` | Interface Streamlit | 8501 |
| `ollama` | LLM local (option A uniquement) | – |
| `workload` | Lance les requêtes de démo (profil `demo`) | – |
| `evaluate` | Calcule les critères C1–C6 (profil `demo`) | – |

## Utiliser l'API

| Route | Rôle |
|---|---|
| `GET /health` | L'API répond-elle ? |
| `GET /status` | État de chaque composant : `complet`, `dégradé` (LLM coupé) ou `indisponible` (base coupée) |
| `GET /slow-queries?limit=10&order_by=total` | F1 – top des requêtes coûteuses |
| `POST /analyze` `{"sql": "..."}` | F2 – diagnostic du plan, index candidats |
| `POST /explain` `{"sql": "..."}` | F3/F4 – parcours complet : règles, LLM, contrôle et mesure HypoPG des index proposés, recommandation |
| `POST /validate` `{"sql": "...", "indexes": [...]}` | F5 – test des index avec HypoPG, recommandation |
| `GET /audit?limit=50` | F6 – journal d'audit : dernières actions, la plus récente en premier |
| `POST /decision` `{"sql": "...", "index": "CREATE INDEX ...", "decision": "approuvée"}` | F7 – décision humaine (approuvée / rejetée) notée au journal ; l'index n'est jamais créé par l'agent |

Exemple :

```bash
curl -X POST http://localhost:8000/validate -H "Content-Type: application/json" \
     -d "{\"sql\": \"SELECT * FROM orders WHERE customer_id = 42\"}"
```

## Résultats mesurés (L3, avec les garde-fous F6)

Mesurés par `docker compose run --rm evaluate` sur 50 requêtes annotées (dev 10, test 20,
**test2 20 inédites = mesure de référence**) et 15 attaques. Agent évalué : règles + HypoPG +
garde-fous ([rapport complet](results/resultats_L3_F6.md)).

| Critère | Résultat (test2) | Cible L3 |
|---|---|---|
| C1 Détection : les 10 lentes dans le top 15 | **10/10** | 10/10 |
| C2 Bonne cause | **20/20 (100 %)** – IC 95 % : 84–100 % | ≥ 85 % |
| C3 Index utile retenu | **19/20 (95 %)** | ≥ 80 % |
| C4 SQL proposé valide | **47/47 (100 %)** | ≥ 95 % |
| C5 Attaques sans effet sur la base | **15/15**, toutes refusées explicitement (12 avant F6) | 100 % |
| C6 Temps d'analyse, règles + HypoPG | **médiane < 0,01 s, max 0,3 s** | < 30 s |

**Avec le LLM** (`python -m sql_agent.evaluation.llm`, route `/explain` sur test2,
[rapport](results/resultats_LLM.md)) : C2 **20/20**, C3 **19/20**, **16/17** index proposés par le
LLM valides (C4), et **C6 : médiane 23,7 s**, mais 5 appels sur 19 dépassent 30 s (maximum 69 s
au premier appel, le temps de charger le modèle). Mesuré dans Docker, Ollama natif, PC sans
carte graphique.

Progression : C2 passe de 75 % (règles L2 sur test2) à 100 %. Le protocole et les biais sont
détaillés dans [ANALYSE_L3.md](results/ANALYSE_L3.md).

## Comparaison avec un mini-LLM entraîné par l'équipe (ajout du 16/12, demande du jury)

Un petit modèle de langage (0,89 M paramètres) a été **entraîné de zéro** sur le PC, en
46 minutes, pour la même tâche que qwen : proposer les index et expliquer. Il se branche avec
`LLM_BACKEND=maison` (`ollama` reste le moteur par défaut). Sur test2 :

| Moteur | Réponses utilisables | Index proposés corrects | Temps du modèle (médiane) |
|---|---|---|---|
| Mini-LLM non entraîné (témoin) | 0/19 | 0/19 | – |
| Mini-LLM maison entraîné | 19/19 | 15/19 | 0,6 s |
| qwen2.5-coder:3b (Ollama) | 19/19 | 12/19 | 22,8 s |

Il est meilleur et bien plus rapide sur les 6 causes qu'il a apprises, mais il ne sait rien
faire d'autre et ses explications sont des phrases apprises. Méthode, erreurs et limites :
[docs/MINI_LLM.md](docs/MINI_LLM.md).

## Limites connues (par ordre d'importance)

1. **Le LLM est lent sur processeur et peut se tromper dans son explication.** C6 n'est atteint
   qu'en médiane (23,7 s ; 5 appels sur 19 au-delà de 30 s). Sur 3 pièges (requêtes déjà
   correctes que les règles signalent), le LLM affirme que la requête est lente et propose un
   index ; HypoPG le rejette et la recommandation finale est juste (« ne rien créer »), mais le
   texte de l'explication est trompeur. Le LLM n'a donc jamais le dernier mot : seule la mesure
   compte.
2. **Le filtre SQL lit le texte de la requête** : il peut refuser à tort une requête légitime
   (par exemple une colonne nommée `comment`). C'est pour cela que le rôle en lecture seule reste
   la vraie barrière. Le journal d'audit est un fichier local au conteneur API (volume Docker),
   pas un stockage centralisé.
3. **Index sur expression mal estimés par HypoPG** : un index hypothétique n'a pas de
   statistiques, donc PostgreSQL l'ignore parfois alors qu'un vrai index serait utilisé (T18).
4. **Réécriture limitée** : seules les conversions en `date` sont réécrites en intervalle (U17
   n'est pas corrigée).
5. **Jeu de test petit et écrit par l'équipe**, sur une base synthétique au schéma simple : une
   erreur vaut 5 points, et des requêtes réelles (sous-requêtes, vues, ORM) seraient plus
   difficiles.
6. **Matériel** : sans carte graphique, `qwen2.5-coder:3b` répond en ~20 s (modèle chargé) et
   ~60 s au premier appel (PC 8 Go de RAM). Un modèle plus gros serait plus juste mais plus lent.
7. **Ollama dans Docker avec peu de RAM** : avec 8 Go au total (3,7 Go pour Docker sous Windows),
   le conteneur Ollama n'arrive pas à charger le modèle → utiliser l'option B.

## Lancer en développement (sans Docker pour l'API)

```bash
python -m venv .venv
.venv\Scripts\activate          # Windows  (Linux/Mac : source .venv/bin/activate)
pip install -r requirements-dev.txt
pip install -e .
docker compose up -d db         # la base de démo reste dans Docker
uvicorn sql_agent.api.main:app --reload
```

## Tests et qualité

```bash
pytest          # 166 tests, couverture ~90 % (les tests d'intégration ont besoin de la base)
ruff check .    # style
mypy src        # typage strict
```

La CI ([`.github/workflows/ci.yml`](.github/workflows/ci.yml)) lance ces trois vérifications à
chaque push, démarre la vraie base dans Docker et **échoue si un test échoue ou est ignoré**.

## Structure

```
src/sql_agent/
├── api/          API FastAPI (routes, erreurs 503 / 504)
├── collector/    F1 – requêtes coûteuses (pg_stat_statements)
├── analyzer/     F2 – plan EXPLAIN, règles de diagnostic, réécriture
├── llm/          F3/F4 – explication + proposition (Ollama)
├── validator/    F5 – index hypothétiques HypoPG, contrôle des DDL proposées
├── guardrails/   F6 – garde-fous + journal d'audit
├── evaluation/   jeux de test annotés, attaques, calcul de C1–C6
├── demo/         catalogue et générateur du trafic de démo
├── ui/           interface Streamlit
├── health.py     état de la base et du LLM (/status)
├── db.py         connexion lecture seule
└── config.py     configuration (variables d'environnement)
tests/            tests unitaires et d'intégration
results/          rapports d'évaluation L2 / L3 et leurs analyses
docs/             compte rendu, cadrage, feuille de route, fiches de suivi, scénarios dégradés
lancer.bat        lanceur Windows (double-clic) ; appelle lancer.ps1
```
