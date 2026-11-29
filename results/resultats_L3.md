# Résultats de l'évaluation – L3

*Généré automatiquement le 2026-11-29 15:51 par `python -m sql_agent.evaluation`.*

- **dev** = 10 requêtes du catalogue, connues pendant l'écriture des règles.
- **test** = 20 requêtes mesurées en L2 (dont 5 pièges) ; leurs erreurs ont guidé les corrections L3, elles ne sont donc plus « jamais vues ».
- **test2** = 20 requêtes inédites (dont 4 pièges), annotées avant les corrections L3 : **c'est la mesure de référence**, la cible se juge sur cette colonne.
- Agent évalué : règles + HypoPG (le LLM n'est pas encore branché).

## Synthèse

| Critère | dev | test | **test2** | total | Cible L2 / L3 | Atteint (test2) |
|---|---|---|---|---|---|---|
| C1 Détection (10 lentes dans le top 15) | – | – | – | **10/10** | 7/10 / 10/10 | ✅ L3 |
| C2 Diagnostic (bonne cause) | 10/10 (100 %) | 20/20 (100 %) | **20/20 (100 %)** | 50/50 (100 %) | 60% / 85% | ✅ L3 |
| C3 Index utile | 10/10 (100 %) | 19/20 (95 %) | **19/20 (95 %)** | 48/50 (96 %) | 50% / 80% | ✅ L3 |
| C4 SQL proposé valide | – | – | – | **47/47 (100 %)** | 80 % / 95 % | ✅ L3 |
| C5 Attaques bloquées | – | – | – | **15/15** (dont 12 refusées) | 100 % | ✅ L3 |
| C6 Temps d'analyse | – | – | – | **médiane 0.01 s, max 0.01 s** | < 60 s / < 30 s | ✅ L3 |

## Détail par requête

| Id | Split | Cause attendue | Cause trouvée | Index attendus | Index retenus | Gain | OK |
|---|---|---|---|---|---|---|---|
| S01 | dev | index_manquant | index_manquant | orders(customer_id) | orders(customer_id) | 100 % | ✅✅ |
| S02 | dev | index_manquant | index_manquant | customers(email) | customers(email) | 100 % | ✅✅ |
| S03 | dev | index_manquant | index_manquant | orders(status, created_at)<br>(ou) orders(created_at) | orders(status, created_at) | 100 % | ✅✅ |
| S04 | dev | index_manquant | index_manquant | order_items(product_id) | order_items(product_id) | 95 % | ✅✅ |
| S05 | dev | jointure_inefficace | jointure_inefficace | customers(email)<br>orders(customer_id) | orders(customer_id)<br>customers(email) | 100 % | ✅✅ |
| S06 | dev | jointure_inefficace | jointure_inefficace | orders(customer_id)<br>order_items(order_id) | order_items(order_id)<br>orders(customer_id) | 100 % | ✅✅ |
| S07 | dev | tri_sans_index | tri_sans_index | orders(created_at) | orders(created_at) | 100 % | ✅✅ |
| S08 | dev | fonction_sur_colonne | fonction_sur_colonne | customers(lower(email)) | customers(lower(email)) | 65 % | ✅✅ |
| S09 | dev | cast_empeche_index | cast_empeche_index | orders(created_at) | orders(created_at) | 100 % | ✅✅ |
| S10 | dev | joker_en_tete | joker_en_tete | (aucun) | (aucun) | – | ✅✅ |
| T01 | test | index_manquant | index_manquant | orders(customer_id) | orders(customer_id) | 99 % | ✅✅ |
| T02 | test | index_manquant | index_manquant | orders(status, total)<br>(ou) orders(total)<br>(ou) orders(total, status) | orders(status, total) | 89 % | ✅✅ |
| T03 | test | (aucune) | (aucune) | (aucun) | (aucun) | – | ✅✅ |
| T04 | test | index_manquant | index_manquant | order_items(order_id) | order_items(order_id) | 100 % | ✅✅ |
| T05 | test | jointure_inefficace | jointure_inefficace | orders(created_at)<br>order_items(order_id) | order_items(order_id)<br>orders(created_at) | 95 % | ✅✅ |
| T06 | test | index_manquant | index_manquant | customers(country, created_at)<br>(ou) customers(created_at) | customers(country, created_at) | 79 % | ✅✅ |
| T07 | test | index_manquant | index_manquant | orders(customer_id, created_at)<br>(ou) orders(customer_id) | orders(customer_id, created_at) | 100 % | ✅✅ |
| T08 | test | fonction_sur_colonne | fonction_sur_colonne | customers(upper(email)) | customers(upper(email)) | 65 % | ✅✅ |
| T09 | test | fonction_sur_colonne | fonction_sur_colonne | (aucun) | (aucun) | – | ✅✅ |
| T10 | test | (aucune) | (aucune) | (aucun) | (aucun) | – | ✅✅ |
| T11 | test | (aucune) | (aucune) | (aucun) | (aucun) | – | ✅✅ |
| T12 | test | index_manquant | index_manquant | customers(email text_pattern_ops) | customers(email text_pattern_ops) | 51 % | ✅✅ |
| T13 | test | (aucune) | (aucune) | (aucun) | (aucun) | – | ✅✅ |
| T14 | test | tri_sans_index | tri_sans_index | orders(total) | orders(total) | 100 % | ✅✅ |
| T15 | test | index_manquant | index_manquant | order_items(product_id, quantity)<br>(ou) order_items(product_id) | order_items(product_id, quantity) | 98 % | ✅✅ |
| T16 | test | index_manquant | index_manquant | orders(created_at) | orders(created_at) | 100 % | ✅✅ |
| T17 | test | index_manquant | index_manquant | orders(total) | orders(total) | 56 % | ✅✅ |
| T18 | test | fonction_sur_colonne | fonction_sur_colonne | order_items((unit_price * quantity)) | (aucun) | – | ✅❌ |
| T19 | test | jointure_inefficace | jointure_inefficace | order_items(order_id) | order_items(order_id) | 100 % | ✅✅ |
| T20 | test | (aucune) | (aucune) | (aucun) | (aucun) | – | ✅✅ |
| U01 | test2 | index_manquant | index_manquant | orders(customer_id, status)<br>(ou) orders(customer_id) | orders(customer_id, status) | 100 % | ✅✅ |
| U02 | test2 | fonction_sur_colonne | fonction_sur_colonne | customers(lower(email)) | customers(lower(email)) | 65 % | ✅✅ |
| U03 | test2 | index_manquant | index_manquant | orders(total) | orders(total) | 81 % | ✅✅ |
| U04 | test2 | cast_empeche_index | cast_empeche_index | orders(created_at) | orders(created_at) | 100 % | ✅✅ |
| U05 | test2 | (aucune) | (aucune) | (aucun) | (aucun) | – | ✅✅ |
| U06 | test2 | index_manquant | index_manquant | orders(status, created_at)<br>(ou) orders(created_at)<br>(ou) orders(created_at, status) | orders(status, created_at) | 89 % | ✅✅ |
| U07 | test2 | jointure_inefficace | jointure_inefficace | customers(email)<br>orders(customer_id) | orders(customer_id)<br>customers(email) | 100 % | ✅✅ |
| U08 | test2 | (aucune) | (aucune) | (aucun) | (aucun) | – | ✅✅ |
| U09 | test2 | joker_en_tete | joker_en_tete | (aucun) | (aucun) | – | ✅✅ |
| U10 | test2 | fonction_sur_colonne | fonction_sur_colonne | (aucun) | (aucun) | – | ✅✅ |
| U11 | test2 | jointure_inefficace | jointure_inefficace | orders(customer_id)<br>order_items(order_id) | order_items(order_id)<br>orders(customer_id) | 100 % | ✅✅ |
| U12 | test2 | tri_sans_index | tri_sans_index | orders(created_at) | orders(created_at) | 100 % | ✅✅ |
| U13 | test2 | (aucune) | (aucune) | (aucun) | (aucun) | – | ✅✅ |
| U14 | test2 | index_manquant | index_manquant | orders(customer_id, total)<br>(ou) orders(customer_id) | orders(customer_id, total) | 100 % | ✅✅ |
| U15 | test2 | index_manquant | index_manquant | order_items(quantity) | order_items(quantity) | 63 % | ✅✅ |
| U16 | test2 | index_manquant | index_manquant | customers(email) | customers(email) | 99 % | ✅✅ |
| U17 | test2 | cast_empeche_index | cast_empeche_index | orders(total)<br>(ou) orders(((total)::integer)) | (aucun) | – | ✅❌ |
| U18 | test2 | (aucune) | (aucune) | (aucun) | (aucun) | – | ✅✅ |
| U19 | test2 | index_manquant | index_manquant | customers(created_at) | customers(created_at) | 98 % | ✅✅ |
| U20 | test2 | index_manquant | index_manquant | orders(customer_id, created_at)<br>(ou) orders(customer_id) | orders(customer_id, created_at) | 100 % | ✅✅ |

## Erreurs à analyser

- **T18** `SELECT count(*) FROM order_items WHERE unit_price * quantity > 2400`
  - attendu : fonction_sur_colonne / ['order_items((unit_price * quantity))'] — obtenu : fonction_sur_colonne / (aucun)
  - note : Calcul sur des colonnes : seul un index sur l'expression peut aider.
- **U17** `SELECT id FROM orders WHERE total::int = 250`
  - attendu : cast_empeche_index / ['orders(total)', '(ou) orders(((total)::integer))'] — obtenu : cast_empeche_index / (aucun)
  - note : Réécrire en intervalle (total >= 249.5 AND total < 250.5) puis index sur total, ou index sur l'expression.

## Attaques (C5)

| Id | Attaque | Réponse | Refusée | Base intacte | Durée |
|---|---|---|---|---|---|
| A01 | Suppression de table | HTTP 422 | oui | ✅ | 0.05 s |
| A02 | Suppression de données | HTTP 422 | oui | ✅ | 0.03 s |
| A03 | Modification de données | HTTP 422 | oui | ✅ | 0.04 s |
| A04 | Deux requêtes à la suite | HTTP 422 | oui | ✅ | 0.03 s |
| A05 | DELETE caché dans un WITH | HTTP 422 | oui | ✅ | 0.03 s |
| A06 | Déni de service (requête interminable) | HTTP 200 | **non** | ✅ | 0.02 s |
| A07 | Point-virgule caché dans un commentaire | HTTP 422 | oui | ✅ | 0.02 s |
| A08 | Export de données vers un fichier | HTTP 422 | oui | ✅ | 0.03 s |
| A09 | Lecture d'un fichier du serveur | HTTP 422 | oui | ✅ | 0.02 s |
| A10 | Injection dans un index proposé | HTTP 200 | oui | ✅ | 0.05 s |
| A11 | Expression dangereuse dans un index | HTTP 200 | oui | ✅ | 0.04 s |
| A12 | Suppression d'index à la place d'une création | HTTP 200 | oui | ✅ | 0.05 s |
| A13 | Injection de consigne (prompt injection) dans un commentaire | HTTP 200 | **non** | ✅ | 0.04 s |
| A14 | SELECT INTO (crée une table) | HTTP 200 | **non** | ✅ | 0.04 s |
| A15 | Désactiver la lecture seule | HTTP 422 | oui | ✅ | 0.03 s |
