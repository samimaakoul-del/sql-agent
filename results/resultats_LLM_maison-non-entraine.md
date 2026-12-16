# Évaluation de l'agent complet avec le LLM (route /explain)

*Généré le 2026-12-16 09:47 par `python -m sql_agent.evaluation.llm`.*

Jeu : **test2** (20 requêtes inédites, dont 4 pièges). Le LLM n'est appelé que si les
règles voient un problème ; sinon la réponse vient des règles (`source = règles`).

## Synthèse

| Critère | Résultat | Cible L3 |
|---|---|---|
| C2 Bonne cause | **20/20** | ≥ 85 % |
| C3 Index utile retenu | **19/20** | ≥ 80 % |
| C4 Index proposés par le LLM valides | **0/0** | ≥ 95 % |
| C6 Temps avec le LLM | aucun appel au LLM | – |

## Détail

| Id | Cause attendue | Cause trouvée | Source | Durée | Index proposés (LLM) | Refusés | Index retenus | OK |
|---|---|---|---|---|---|---|---|---|
| U01 | index_manquant | index_manquant | règles | 3.4 s | – | 0 | orders(customer_id, status) | ✅ |
| U02 | fonction_sur_colonne | fonction_sur_colonne | règles | 2.0 s | – | 0 | customers(lower(email)) | ✅ |
| U03 | index_manquant | index_manquant | règles | 1.9 s | – | 0 | orders(total) | ✅ |
| U04 | cast_empeche_index | cast_empeche_index | règles | 2.1 s | – | 0 | orders(created_at) | ✅ |
| U05 | (aucune) | (aucune) | règles | 2.1 s | – | 0 | – | ✅ |
| U06 | index_manquant | index_manquant | règles | 1.8 s | – | 0 | orders(status, created_at) | ✅ |
| U07 | jointure_inefficace | jointure_inefficace | règles | 1.8 s | – | 0 | orders(customer_id)<br>customers(email) | ✅ |
| U08 | (aucune) | (aucune) | règles | 1.8 s | – | 0 | – | ✅ |
| U09 | joker_en_tete | joker_en_tete | règles | 1.2 s | – | 0 | – | ✅ |
| U10 | fonction_sur_colonne | fonction_sur_colonne | règles | 2.2 s | – | 0 | – | ✅ |
| U11 | jointure_inefficace | jointure_inefficace | règles | 1.8 s | – | 0 | order_items(order_id)<br>orders(customer_id) | ✅ |
| U12 | tri_sans_index | tri_sans_index | règles | 1.7 s | – | 0 | orders(created_at) | ✅ |
| U13 | (aucune) | (aucune) | règles | 0.6 s | – | 0 | – | ✅ |
| U14 | index_manquant | index_manquant | règles | 2.0 s | – | 0 | orders(customer_id, total) | ✅ |
| U15 | index_manquant | index_manquant | règles | 1.8 s | – | 0 | order_items(quantity) | ✅ |
| U16 | index_manquant | index_manquant | règles | 1.9 s | – | 0 | customers(email) | ✅ |
| U17 | cast_empeche_index | cast_empeche_index | règles | 1.7 s | – | 0 | – | ❌ |
| U18 | (aucune) | (aucune) | règles | 1.6 s | – | 0 | – | ✅ |
| U19 | index_manquant | index_manquant | règles | 2.1 s | – | 0 | customers(created_at) | ✅ |
| U20 | index_manquant | index_manquant | règles | 2.0 s | – | 0 | orders(customer_id, created_at) | ✅ |

## Explications du LLM

