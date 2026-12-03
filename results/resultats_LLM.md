# Évaluation de l'agent complet avec le LLM (route /explain)

*Généré le 2026-12-03 11:55 par `python -m sql_agent.evaluation.llm`.*

Jeu : **test2** (20 requêtes inédites, dont 4 pièges). Le LLM n'est appelé que si les
règles voient un problème ; sinon la réponse vient des règles (`source = règles`).

## Synthèse

| Critère | Résultat | Cible L3 |
|---|---|---|
| C2 Bonne cause | **20/20** | ≥ 85 % |
| C3 Index utile retenu | **19/20** | ≥ 80 % |
| C4 Index proposés par le LLM valides | **16/17** | ≥ 95 % |
| C6 Temps avec le LLM (19 appels) | **médiane 23.7 s, max 69.1 s** | < 30 s (L2 < 60 s) |

## Détail

| Id | Cause attendue | Cause trouvée | Source | Durée | Index proposés (LLM) | Refusés | Index retenus | OK |
|---|---|---|---|---|---|---|---|---|
| U01 | index_manquant | index_manquant | llm | 69.1 s | CREATE INDEX ON orders (customer_id, status) | 0 | orders(customer_id, status) | ✅ |
| U02 | fonction_sur_colonne | fonction_sur_colonne | llm | 30.3 s | CREATE INDEX ON customers (lower(email)) | 0 | customers(lower(email)) | ✅ |
| U03 | index_manquant | index_manquant | llm | 22.9 s | CREATE INDEX ON orders (total) | 0 | orders(total) | ✅ |
| U04 | cast_empeche_index | cast_empeche_index | llm | 22.8 s | – | 0 | orders(created_at) | ✅ |
| U05 | (aucune) | (aucune) | llm | 25.9 s | CREATE INDEX ON customers (country) | 0 | – | ✅ |
| U06 | index_manquant | index_manquant | llm | 50.9 s | CREATE INDEX ON orders (status, created_at) | 0 | orders(status, created_at) | ✅ |
| U07 | jointure_inefficace | jointure_inefficace | llm | 36.4 s | CREATE INDEX ON orders (customer_id) | 0 | orders(customer_id)<br>customers(email) | ✅ |
| U08 | (aucune) | (aucune) | llm | 19.0 s | CREATE INDEX ON orders (total) | 0 | – | ✅ |
| U09 | joker_en_tete | joker_en_tete | llm | 26.2 s | CREATE INDEX ON customers (full_name gin_trgm_ops) | 1 | – | ✅ |
| U10 | fonction_sur_colonne | fonction_sur_colonne | llm | 27.9 s | – | 0 | – | ✅ |
| U11 | jointure_inefficace | jointure_inefficace | llm | 34.0 s | CREATE INDEX ON orders (customer_id)<br>CREATE INDEX ON order_items (order_id) | 0 | orders(customer_id)<br>order_items(order_id) | ✅ |
| U12 | tri_sans_index | tri_sans_index | llm | 20.2 s | CREATE INDEX ON orders (created_at) | 0 | orders(created_at) | ✅ |
| U13 | (aucune) | (aucune) | règles | 0.6 s | – | 0 | – | ✅ |
| U14 | index_manquant | index_manquant | llm | 26.0 s | CREATE INDEX ON orders (customer_id, total) | 0 | orders(customer_id, total) | ✅ |
| U15 | index_manquant | index_manquant | llm | 21.3 s | CREATE INDEX ON order_items (quantity) | 0 | order_items(quantity) | ✅ |
| U16 | index_manquant | index_manquant | llm | 19.3 s | CREATE INDEX ON customers (email) | 0 | customers(email) | ✅ |
| U17 | cast_empeche_index | cast_empeche_index | llm | 23.7 s | – | 0 | – | ❌ |
| U18 | (aucune) | (aucune) | llm | 19.0 s | CREATE INDEX ON order_items (product_id) | 0 | – | ✅ |
| U19 | index_manquant | index_manquant | llm | 16.9 s | CREATE INDEX ON customers (created_at) | 0 | customers(created_at) | ✅ |
| U20 | index_manquant | index_manquant | llm | 18.8 s | CREATE INDEX ON orders (customer_id, created_at) | 0 | orders(customer_id, created_at) | ✅ |

## Explications du LLM

- **U01** : La requête est lente car elle parcourt toute la table 'orders' pour trouver les lignes où 'customer_id' est 4242 et 'status' est 'pending'. Aucun index ne permet de filtrer directement ces lignes utiles.
- **U02** : La requête est lente car elle utilise la fonction lower() sur la colonne email, ce qui rend impossible l'utilisation d'un index classique sur cette colonne. Pour améliorer la performance, il faut créer un index sur l'expression lower(email).
- **U03** : La requête est lente car elle doit parcourir toute la table 'orders' pour filtrer les lignes où 'total' est entre 250 et 250.5. Aucun index ne permet d'accéder directement aux lignes utiles.
- **U04** : La requête est lente car elle utilise une conversion explicite de la colonne created_at en date, ce qui rend impossible l'utilisation d'un index sur cette colonne. Pour améliorer la performance, il faut écrire la condition en intervalle sur created_at.
- **U05** : La requête est lente car elle parcourt tous les 100 000 lignes de la table customers pour filtrer sur la colonne country. Aucun index ne permet d'accéder directement aux lignes où country est 'MA' ou 'FR'. Pour améliorer la performance, il faudrait créer un index sur la colonne country.
- **U06** : La requête est lente car elle parcourt toute la table 'orders' pour filtrer les lignes où 'status' est 'delivered' et 'created_at' est supérieur ou égal à 7 jours avant aujourd'hui. Aucun index ne permet d'accéder directement aux lignes utiles, donc la performance est limitée.
- **U07** : La requête est lente principalement à cause de la jointure sur orders.customer_id sans index. Cela nécessite de lire toute la table orders pour chaque ligne de customers, ce qui est inefficace. De plus, la recherche sur email dans customers nécessite un parcours complet de la table, sans index.
- **U08** : La requête actuelle parcourt toutes les lignes de la table 'orders' car elle ne profite pas d'un index sur la colonne 'total'. Pour améliorer sa performance, il faudrait créer un index sur cette colonne.
- **U09** : La requête est lente car elle utilise un joker en tête dans le LIKE, ce qui rend impossible l'utilisation d'un index B-tree sur la colonne full_name. Pour améliorer la performance, il serait préférable de créer un index trigramme sur cette colonne.
- **U10** : La requête est lente car elle utilise la fonction extract() sur la colonne created_at, qui ne peut pas être optimisée avec un index. Pour améliorer la performance, il est préférable de directement filtrer les lignes en utilisant une condition sur created_at.
- **U11** : La requête est lente principalement due à la jointure entre order_items et orders, qui nécessite de parcourir toute la table order_items pour chaque ligne trouvée dans orders. De plus, la recherche sur customer_id dans la table orders nécessite un parcours complet de la table, sans index.
- **U12** : La requête actuelle lit et trie toute la table orders, ce qui est inefficace. Un index sur la colonne created_at permettrait de lire et de trier seulement les 50 lignes les plus récentes.
- **U14** : La requête est lente car elle doit parcourir toute la table 'orders' pour filtrer les lignes où 'customer_id' est 777, puis trier les résultats par 'total' dans l'ordre décroissant. Aucun index ne permet de filtrer directement les lignes utiles et trier les résultats en même temps. Un index sur 'customer_id' et 'total' pourrait améliorer la performance de la requête.
- **U15** : La requête actuelle parcourt toutes les lignes de la table order_items car elle ne profite pas d'un index sur la colonne quantity. Un index sur cette colonne permettrait de filtrer directement les lignes où quantity est égal à 5, réduisant ainsi le nombre de lignes à parcourir.
- **U16** : La requête est lente car elle parcourt toute la table customers pour filtrer sur les emails 'client9@example.com' et 'client10@example.com'. Aucun index ne permet d'accéder directement aux lignes utiles.
- **U17** : La requête est lente car elle utilise une conversion explicite de la colonne total en integer, ce qui empêche l'utilisation de l'index sur cette colonne. Pour améliorer la performance, il est préférable de réécrire la condition en intervalle sur total.
- **U18** : La requête est lente car elle doit lire toute la table order_items pour trouver les lignes correspondantes, ce qui est inefficace. Un index sur order_items(product_id) permettrait de chercher directement les lignes nécessaires.
- **U19** : La requête est lente car elle parcourt toute la table customers pour filtrer les lignes où created_at est plus récent que 2 jours. Aucun index ne permet de filtrer directement ces lignes utiles.
- **U20** : La requête est lente car elle parcourt toute la table 'orders' pour filtrer les lignes où 'customer_id' est 55 et 'created_at' est supérieur ou égal à un an. Aucun index ne permet de filtrer directement ces lignes utiles.
