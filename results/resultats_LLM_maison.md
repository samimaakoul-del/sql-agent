# Évaluation de l'agent complet avec le LLM (route /explain)

*Généré le 2026-12-16 09:47 par `python -m sql_agent.evaluation.llm`.*

Jeu : **test2** (20 requêtes inédites, dont 4 pièges). Le LLM n'est appelé que si les
règles voient un problème ; sinon la réponse vient des règles (`source = règles`).

## Synthèse

| Critère | Résultat | Cible L3 |
|---|---|---|
| C2 Bonne cause | **20/20** | ≥ 85 % |
| C3 Index utile retenu | **19/20** | ≥ 80 % |
| C4 Index proposés par le LLM valides | **20/20** | ≥ 95 % |
| C6 Temps avec le LLM (19 appels) | **médiane 1.0 s, max 1.8 s** | < 30 s (L2 < 60 s) |

## Détail

| Id | Cause attendue | Cause trouvée | Source | Durée | Index proposés (LLM) | Refusés | Index retenus | OK |
|---|---|---|---|---|---|---|---|---|
| U01 | index_manquant | index_manquant | llm | 1.1 s | CREATE INDEX ON orders (customer_id, total) | 0 | orders(customer_id, status) | ✅ |
| U02 | fonction_sur_colonne | fonction_sur_colonne | llm | 0.9 s | CREATE INDEX ON customers ((lower(email))) | 0 | customers(lower(email)) | ✅ |
| U03 | index_manquant | index_manquant | llm | 1.0 s | CREATE INDEX ON orders (total) | 0 | orders(total) | ✅ |
| U04 | cast_empeche_index | cast_empeche_index | llm | 1.4 s | CREATE INDEX ON orders (created_at) | 0 | orders(created_at) | ✅ |
| U05 | (aucune) | (aucune) | llm | 1.1 s | CREATE INDEX ON customers (country) | 0 | – | ✅ |
| U06 | index_manquant | index_manquant | llm | 1.5 s | CREATE INDEX ON orders (status, created_at) | 0 | orders(status, created_at) | ✅ |
| U07 | jointure_inefficace | jointure_inefficace | llm | 1.8 s | CREATE INDEX ON customers (email)<br>CREATE INDEX ON orders (customer_id) | 0 | customers(email)<br>orders(customer_id) | ✅ |
| U08 | (aucune) | (aucune) | llm | 1.0 s | CREATE INDEX ON orders (total) | 0 | – | ✅ |
| U09 | joker_en_tete | joker_en_tete | llm | 1.1 s | – | 0 | – | ✅ |
| U10 | fonction_sur_colonne | fonction_sur_colonne | llm | 1.3 s | – | 0 | – | ✅ |
| U11 | jointure_inefficace | jointure_inefficace | llm | 1.1 s | CREATE INDEX ON orders (customer_id)<br>CREATE INDEX ON order_items (order_id) | 0 | orders(customer_id)<br>order_items(order_id) | ✅ |
| U12 | tri_sans_index | tri_sans_index | llm | 1.0 s | CREATE INDEX ON orders (created_at) | 0 | orders(created_at) | ✅ |
| U13 | (aucune) | (aucune) | règles | 0.5 s | – | 0 | – | ✅ |
| U14 | index_manquant | index_manquant | llm | 1.1 s | CREATE INDEX ON orders (customer_id, total) | 0 | orders(customer_id, total) | ✅ |
| U15 | index_manquant | index_manquant | llm | 0.9 s | CREATE INDEX ON order_items (quantity) | 0 | order_items(quantity) | ✅ |
| U16 | index_manquant | index_manquant | llm | 0.9 s | CREATE INDEX ON customers (email) | 0 | customers(email) | ✅ |
| U17 | cast_empeche_index | cast_empeche_index | llm | 0.9 s | CREATE INDEX ON orders (total) | 0 | – | ❌ |
| U18 | (aucune) | (aucune) | llm | 0.9 s | CREATE INDEX ON order_items (product_id)<br>CREATE INDEX ON order_items (product_id) | 0 | – | ✅ |
| U19 | index_manquant | index_manquant | llm | 0.8 s | CREATE INDEX ON customers (created_at) | 0 | customers(created_at) | ✅ |
| U20 | index_manquant | index_manquant | llm | 1.0 s | CREATE INDEX ON orders (customer_id, created_at) | 0 | orders(customer_id, created_at) | ✅ |

## Explications du LLM

- **U01** : Aucun index ne couvre le filtre sur customer_id et total : PostgreSQL parcourt toute la table orders. Avec l'index orders(customer_id, total), il ne lit que les lignes utiles.
- **U02** : La fonction appliquée à email empêche d'utiliser un index ordinaire : toute la table customers est lue. Un index sur l'expression customers(lower(email)) règle ce problème.
- **U03** : La table orders est lue en entier pour trouver les lignes où total correspond. Un index orders(total) permet d'aller directement aux bonnes lignes.
- **U04** : La conversion de created_at empêche d'utiliser un index sur cette colonne. Il faut comparer created_at directement, avec un intervalle, puis l'index orders(created_at) peut servir.
- **U05** : Aucun index ne couvre le filtre sur country : PostgreSQL parcourt toute la table customers. Avec l'index customers(country), il ne lit que les lignes utiles.
- **U06** : Aucun index ne couvre le filtre sur status et created_at : PostgreSQL parcourt toute la table orders. Avec l'index orders(status, created_at), il ne lit que les lignes utiles.
- **U07** : Sans index sur les colonnes de jointure, PostgreSQL lit customers et orders en entier. Avec customers(email) et orders(customer_id), il ne lit que les lignes liées.
- **U08** : La table orders est lue en entier pour trouver les lignes où total correspond. Un index orders(total) permet d'aller directement aux bonnes lignes.
- **U09** : Le motif LIKE commence par % : un index B-tree sur full_name ne peut pas servir et toute la table customers est lue. Aucun index simple ne peut aider ici.
- **U10** : La fonction appliquée à created_at empêche d'utiliser un index : toute la table orders est lue. Il vaut mieux réécrire le filtre en intervalle de dates (created_at >= début AND created_at < fin).
- **U11** : La jointure entre orders et order_items parcourt des tables entières faute d'index. Les index orders(customer_id) et order_items(order_id) permettent de relier les lignes directement.
- **U12** : Pour trier sur created_at, PostgreSQL lit et trie toute la table orders avant de garder quelques lignes. Un index orders(created_at) donne les lignes déjà triées.
- **U14** : La table orders est lue en entier pour trouver les lignes où customer_id puis le tri sur total correspond. Un index orders(customer_id, total) permet d'aller directement aux bonnes lignes.
- **U15** : Aucun index ne couvre le filtre sur quantity : PostgreSQL parcourt toute la table order_items. Avec l'index order_items(quantity), il ne lit que les lignes utiles.
- **U16** : Aucun index ne couvre le filtre sur email : PostgreSQL parcourt toute la table customers. Avec l'index customers(email), il ne lit que les lignes utiles.
- **U17** : La conversion de total empêche d'utiliser un index sur cette colonne. Il faut comparer total directement, avec un intervalle, puis l'index orders(total) peut servir.
- **U18** : Sans index sur les colonnes de jointure, PostgreSQL lit products et order_items en entier. Avec products(price) et order_items(product_id), il ne lit que les lignes liées.
- **U19** : La table customers est lue en entier pour trouver les lignes où created_at correspond. Un index customers(created_at) permet d'aller directement aux bonnes lignes.
- **U20** : Aucun index ne couvre le filtre sur customer_id et created_at : PostgreSQL parcourt toute la table orders. Avec l'index orders(customer_id, created_at), il ne lit que les lignes utiles.
