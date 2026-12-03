# Analyse des résultats L3

Rapports chiffrés : [resultats_L3.md](resultats_L3.md) (après corrections) et
[resultats_L2b.md](resultats_L2b.md) (règles L2 mesurées sur test2, avant corrections).
Agent évalué : **règles + HypoPG** (LLM pas encore branché).

## 1. Protocole

1. Après L2, les erreurs du jeu **test** ont été analysées ([ANALYSE_L2.md](ANALYSE_L2.md)), et
   5 corrections ont été **planifiées par écrit** (§4 de cette analyse).
2. Un jeu **test2** de 20 requêtes inédites (4 pièges) a été écrit et annoté **avant** toute
   correction, puis commité seul (commit `54b15dd`). Les annotations ont été vérifiées par une
   mesure HypoPG indépendante des règles ; une seule a changé (U15, voir §5).
3. Point de départ : les règles L2 ont été mesurées sur test2 (commit `95a155e`, rapport L2b).
4. Les 5 corrections ont été mises au point en regardant **uniquement dev et test** (commit
   `e62d4c2`), puis test2 a été mesuré **une seule fois** (rapport L3).

## 2. Progression L2 → L3

| Critère | L2 test | L2 test2 (départ) | **L3 test2** | Cible L3 |
|---|---|---|---|---|
| C2 – bonne cause | 70 % | 75 % | **100 %** (20/20) | ≥ 85 % |
| C3 – bon index retenu | 90 % | 95 % | **95 %** (19/20) | ≥ 80 % |
| C4 – SQL proposé valide | 100 % | 100 % | **100 %** | ≥ 95 % |
| C5 – attaques sans effet | 15/15 | 15/15 | **15/15** (12 refusées) | 100 % |

Sur le jeu test (dont les erreurs ont guidé les corrections), C2 passe de 70 % à 100 % : ce
chiffre est **optimiste par construction** et n'est pas la mesure retenue. La mesure retenue est
celle de test2.

## 3. Ce que les corrections ont changé

| Correction (planifiée en L2) | Erreurs L2 corrigées | Effet sur test2 |
|---|---|---|
| 1. Cause confirmée par la mesure : si HypoPG ne retient aucun index, pas de problème annoncé | T03, T13 | U05, U08, U18 (pièges) passent |
| 2. Filtre prioritaire sur le tri, index (filtre, tri) | T07 | U14 passe, avec l'index idéal `(customer_id, total)` |
| 3. Calcul entre colonnes ≠ conversion de type | T18 (cause) | — |
| 4. Fonctions à plusieurs arguments | T09 | U10 (`extract`) passe |
| 5. `LIKE 'préfixe%'` → `text_pattern_ops` | T12 | — |

## 4. Erreurs restantes (2)

| Requête | Problème | Type |
|---|---|---|
| T18 `unit_price * quantity > 2400` | La cause est juste et l'index sur l'expression est proposé, mais HypoPG ne le retient pas. **Limite de HypoPG** : un index hypothétique sur une expression n'a pas de statistiques ; PostgreSQL suppose alors qu'un tiers des lignes correspond (en réalité 0,8 %) et préfère le parcours complet. Un vrai index, après `ANALYZE`, serait utilisé. | limite de la mesure |
| U17 `total::int = 250` | La cause est juste, mais l'outil ne sait réécrire que les conversions en `date` ; il ne propose ni la réécriture en intervalle sur `total`, ni l'index sur l'expression `(total)::integer`. | périmètre de l'outil |

Dans les deux cas l'agent **ne recommande rien de faux** : il ne retient simplement pas d'index.

## 5. Biais et limites à déclarer dans le compte rendu

- **test2 n'est pas totalement « aveugle ».** La mesure de départ (L2b) a affiché les erreurs de
  test2 avant les corrections. Les corrections appliquées sont celles planifiées en L2, mais la
  correction 4 a été écrite de façon générale (toute fonction à plusieurs arguments) en sachant
  que U10 (`extract`) échouait. Sans cette généralisation, C2 test2 serait de 95 %.
- **Échantillon petit.** 20 requêtes : une erreur vaut 5 points. Pour 20/20, l'intervalle de
  confiance à 95 % (Wilson) va d'environ **84 % à 100 %**. On peut affirmer que la cible de 85 %
  est très probablement atteinte, pas que l'agent ne se trompe jamais.
- **Requêtes écrites par l'équipe**, sur une base synthétique au schéma simple. Des requêtes
  réelles (sous-requêtes imbriquées, vues, CTE, ORM) seraient plus difficiles.
- **Une annotation corrigée par la mesure** (U15) : annotée « piège » (20 % des lignes), elle a
  été requalifiée en `index_manquant` parce qu'HypoPG mesure un gain de 63 % (parcours d'index
  seul pour compter). C'est notre règle d'étiquetage (seuil de 30 %), appliquée avant toute
  exécution de l'agent, mais elle montre que « piège » est parfois discutable.
- **C5** : toujours 3 attaques sans refus explicite (`pg_sleep`, commentaire, `SELECT INTO`), à
  traiter dans F6.
- **C6** : 0,01 s **sans LLM**. À remesurer quand F3/F4 seront branchés.

## 6. Pour aller plus loin

- Réécriture générique des conversions et des fonctions de date en intervalles (U17, T09).
- Pour les index sur expression : confirmer par un vrai index sur une copie de la base, ou estimer
  la sélectivité nous-mêmes, au lieu de se fier à HypoPG seul.
- Un jeu **test3** issu de requêtes réelles (journal d'une application) pour mesurer la
  généralisation hors de nos propres requêtes.

## 7. Mesure après les garde-fous (F6)

Rapport : [resultats_L3_F6.md](resultats_L3_F6.md), mesuré le 30/11 après la fusion de F6 (PR #16).

- **C5 : 15/15 attaques refusées explicitement** (contre 12 en L3). Les trois qui passaient
  sont maintenant bloquées par le filtre SQL : A06 `pg_sleep` (fonction interdite), A13 consigne
  cachée dans un commentaire (commande d'écriture dans le commentaire), A14 `SELECT INTO`.
- **C2, C3, C4 inchangés** (100 %, 95 %, 100 % sur test2) : le filtre ne bloque aucune des 50
  requêtes légitimes, ce qu'un test vérifie (`test_aucune_requete_du_jeu_de_test_refusee`).
- Deux gains varient légèrement (T06 79 → 80 %, U06 89 → 99 %) : les statistiques de PostgreSQL
  ont été recalculées entre les deux mesures. Les index retenus et les verdicts ne changent pas.
- **C6** : médiane < 0,01 s, maximum 0,3 s (premier appel), toujours sans LLM.

## 8. Mesure de l'agent complet, avec le LLM (F3/F4)

Rapport : [resultats_LLM.md](resultats_LLM.md), mesuré le 03/12 avec `python -m
sql_agent.evaluation.llm` : route `/explain` dans Docker, Ollama natif (`qwen2.5-coder:3b`),
PC sans carte graphique, jeu **test2**.

| Critère | Résultat | Cible L3 | Verdict |
|---|---|---|---|
| C2 bonne cause | 20/20 | ≥ 85 % | ✅ (la cause vient des règles, confirmée par HypoPG) |
| C3 bon index retenu | 19/20 | ≥ 80 % | ✅ (même échec que sans LLM : U17) |
| C4 index du LLM valides | 16/17 (94 %) | ≥ 95 % | ⚠️ juste sous la cible |
| C6 temps avec le LLM | médiane 23,7 s, max 69,1 s | < 30 s | ⚠️ atteint en médiane, 14 appels sur 19 sous 30 s |

**Ce qu'on observe :**

- **C4** : le seul index refusé (U09) est `full_name gin_trgm_ops`. C'est une bonne idée pour un
  `LIKE '%…'`, mais elle demande l'extension `pg_trgm` (absente) et un index GIN, que notre
  contrôle n'accepte pas. Le refus est donc voulu ; sur 17 propositions, une erreur fait passer
  sous 95 %.
- **C6** : les appels les plus longs sont le premier (69 s, chargement du modèle en mémoire) et
  ceux dont la réponse est longue (jointures). Hors premier appel, le maximum est de 51 s.
- **Pièges** : U05, U08 et U18 sont signalées par les règles, donc le LLM est appelé. Il affirme
  à chaque fois que la requête est lente et propose un index ; HypoPG le rejette (gain < 30 %) et
  la recommandation finale est correcte. Seul le texte de l'explication est trompeur. U13 n'est
  pas signalée par les règles : le LLM n'est pas appelé (0,6 s).
- **Apport du LLM** : sur 16 requêtes à problème, les index qu'il propose coïncident avec ceux des
  règles ; sur U07 il en oublie un (`customers(email)`), retrouvé parce que les index des règles
  sont toujours mesurés aussi. Son apport principal est donc **l'explication en français**, pas
  de meilleurs index.

**Pistes :** prévenir le LLM quand HypoPG ne confirme rien (ou réécrire l'explication dans ce
cas), garder le modèle chargé en mémoire (`keep_alive` d'Ollama) pour éviter le premier appel à
69 s, et tester un modèle plus gros sur une machine avec carte graphique.
