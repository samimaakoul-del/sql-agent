# Mini-LLM maison : un modèle entraîné par l'équipe, comparé à qwen2.5-coder

> Ajouté le 16/12/2026, **après la soutenance du 14/12**, à la demande du jury :
> tester l'agent avec un LLM que nous entraînons nous-mêmes avant de passer à Ollama.
> Le reste du projet (règles, HypoPG, garde-fous) n'a pas changé.

## 1. Ce que fait le modèle

Il remplace le LLM d'Ollama dans l'agent, pour la même tâche : à partir de la requête, de la
cause trouvée par les règles et des colonnes des tables, il écrit **les index à proposer** et
**une courte explication en français**.

```
cause: index_manquant
sql: SELECT * FROM orders WHERE customer_id = 4242
tables: orders(created_at, customer_id, id, status, total)
=>
index: orders(customer_id)
explication: La table orders est lue en entier pour trouver les lignes où customer_id …
```

Sa réponse est convertie dans le même JSON que celui demandé à Ollama, puis passe par les
**mêmes garde-fous** : contrôle strict du `CREATE INDEX` (`validator/ddl.py`), mesure HypoPG,
validation humaine. Il n'a pas plus de droits que qwen.

## 2. Le modèle

| | |
|---|---|
| Type | Transformer décodeur (comme GPT), **entraîné à partir de zéro**, caractère par caractère |
| Taille | 4 couches, 4 têtes d'attention, dimension 128, contexte 512 caractères : **0,89 M paramètres** (qwen2.5-coder:3b : environ 3 000 M) |
| Entraînement | PyTorch sur le processeur du PC (sans carte graphique) : 2 000 pas de 16 exemples, AdamW, **46 minutes** |
| Perte | calculée sur la réponse seulement ; validation : 4,75 au départ → 0,25 (pas 500) → **0,003** (pas 2 000) |
| Génération | décodage glouton (équivalent de `temperature = 0`), en **numpy** dans l'API : PyTorch n'est pas dans l'image Docker. Écart numpy / PyTorch vérifié : 2·10⁻⁶ |
| Fichiers | `src/sql_agent/llm/maison/` ; poids dans `poids/mini_llm.npz` (3,3 Mo) |

## 3. Les données d'entraînement

- **30 000 exemples synthétiques** générés par `python -m sql_agent.llm.maison.data`, pour les
  6 causes : égalité, `IN`, `OR`, intervalles, deux colonnes, filtre + tri, sous-requêtes,
  préfixe `LIKE 'abc%'`, `lower()/upper()`, `date_trunc/extract`, calculs, conversions
  (`::date`, `::int`), joker en tête, jointures et `NOT EXISTS`.
- Sur le schéma de la base de démo **et sur 10 schémas inventés** (users, invoices, events…) :
  le modèle doit recopier les noms lus dans la question, pas les apprendre par cœur.
- **test2 n'a pas servi à l'entraînement.** Les modèles de requêtes ont été écrits à partir
  des 6 causes et des jeux dev/test. Tout exemple généré qui a la même forme qu'une requête de
  test2 (valeurs mises à part) est retiré : 94 exemples retirés. Limite : les modèles de
  requêtes ressemblent forcément aux requêtes de test2, puisque les deux décrivent les mêmes
  causes sur le même schéma.

## 4. Protocole de comparaison

Trois moteurs, sur les 20 requêtes de **test2**, avec la même route `/explain` dans Docker
(règles → moteur → contrôle → HypoPG) :

1. **mini-LLM non entraîné** : le même réseau avec ses poids aléatoires de départ (témoin) ;
2. **mini-LLM maison** entraîné ;
3. **qwen2.5-coder:3b** via Ollama (mesure du 03/12, `results/resultats_LLM.json`).

```powershell
$env:LLM_BACKEND = "maison-non-entraine"; docker compose up -d api
python -m sql_agent.evaluation.llm --suffixe maison-non-entraine
$env:LLM_BACKEND = "maison"; docker compose up -d api
python -m sql_agent.evaluation.llm --suffixe maison
python -m sql_agent.evaluation.comparaison
```

Nouvel indicateur : **index proposés corrects**, c'est-à-dire les index écrits *par le modèle
lui-même* sont ceux de l'annotation. C3 ne suffit pas pour comparer les moteurs : l'agent
mesure toujours aussi les index des règles, donc C3 reste le même quel que soit le moteur.

## 5. Résultats

Mesuré le 16/12/2026 (`results/comparaison_LLM.md`, détail dans `results/resultats_LLM_maison*.md`).
Le moteur est sollicité pour 19 requêtes sur 20 (U13 : les règles ne voient rien).

| Moteur | Réponses utilisables | Index proposés corrects | Index proposés valides (C4) | C2 | C3 | Temps du modèle (médiane / max) |
|---|---|---|---|---|---|---|
| Mini-LLM **non entraîné** (témoin) | 0/19 | 0/19 | – | 20/20 | 19/20 | – |
| Mini-LLM **maison** (0,89 M param.) | **19/19** | **15/19** | **20/20** | 20/20 | 19/20 | **0,6 s / 1,3 s** |
| qwen2.5-coder:3b (Ollama) | 19/19 | 12/19 | 16/17 | 20/20 | 19/20 | 22,8 s / 59,0 s |

**Ce que montrent les chiffres :**

- **Sans entraînement, rien ne marche** : le réseau aux poids aléatoires écrit des caractères
  au hasard, aucune réponse n'est utilisable, et l'agent revient aux règles à chaque fois
  (mode dégradé, comme si Ollama était coupé). C'est l'entraînement qui apporte tout.
- **Entraîné, il fait mieux que qwen sur cette tâche précise** : 15 index proposés corrects
  sur 19 contre 12, tous valides, et environ **35 fois plus vite** (0,6 s contre 22,8 s en
  médiane, sur le même processeur). La cible C6 (< 30 s) est tenue pour chaque appel.
- **C2 et C3 ne bougent pas** : la cause vient des règles et c'est HypoPG qui décide de l'index.
  Le moteur change l'explication et les propositions, pas la décision finale.

**Ses erreurs (4/19)** :

| Requête | Proposé | Attendu | Analyse |
|---|---|---|---|
| U01 | `orders(customer_id, total)` | `orders(customer_id, status)` | il a écrit `total` au lieu de `status` : une colonne qui existe, mais pas celle de la requête (hallucination) |
| U05, U08, U18 | un index | aucun (pièges) | les règles signalent un problème, il propose donc un index ; HypoPG le rejette (gain < 30 %). Même erreur que qwen sur ces 3 pièges |

qwen se trompe sur ces 3 pièges aussi, et en plus sur U04 et U17 (aucun index proposé),
U07 (un index sur deux) et U09 (index GIN refusé par le contrôle).

**Pourquoi ne pas le garder à la place de qwen** (Ollama reste le moteur par défaut) :

- **il ne sait faire que ce qu'on lui a montré** : 6 causes, des formes de requêtes connues,
  des explications tirées de quelques phrases types. Sur une requête d'une autre forme
  (sous-requête complexe, vue, ORM), il produirait n'importe quoi ; qwen garde un raisonnement
  général ;
- **ses explications sont des phrases apprises**, parfois fausses : sur U18 il cite
  `products(price)` dans l'explication alors qu'il ne le propose pas ;
- **la comparaison l'avantage** : ses données d'entraînement ont été écrites pour les mêmes
  6 causes et le même schéma que test2, alors que qwen n'a jamais vu ce projet.

Conclusion : un petit modèle spécialisé, entraîné en 46 minutes sur un PC, suffit pour la
partie « proposer un index » sur des cas connus. La valeur de qwen est ailleurs : expliquer
des cas imprévus. Dans les deux cas, ce sont les règles et HypoPG qui garantissent la
fiabilité de la recommandation.

## 6. Réentraîner

```powershell
pip install -r requirements-train.txt --index-url https://download.pytorch.org/whl/cpu --extra-index-url https://pypi.org/simple
python -m sql_agent.llm.maison.data
python -m sql_agent.llm.maison.train --steps 2000 --batch 16
```
