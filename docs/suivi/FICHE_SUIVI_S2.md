# Fiche de suivi – Semaine 2 (L2 : MVP mesuré)

|  |  |
|---|---|
| Équipe | Ahmed Sami Maakoul, Youssef Agoub |
| Période | 23/11/2026 → 30/11/2026 |
| Dépôt | https://github.com/samimaakoul-del/sql-agent |

---

## 1. Livrable prévu / livrable obtenu

**Prévu (fiche de suivi n°1, §6)** : MVP qui atteint les cibles L2 (C2 ≥ 60 %, C3 ≥ 50 %, C4 ≥ 80 %,
C5 = 100 %, C6 < 60 s), CI au vert, PR relues et fusionnées.

| Élément prévu | Responsable | État | Preuve |
|---|---|---|---|
| Relire et fusionner les PR de la semaine 1 | Youssef / Ahmed Sami | ✅ fait le 29/11 (en retard, voir écarts) | PR #1 à #7 |
| F2 : analyseur EXPLAIN par règles | Ahmed Sami | ✅ | commit `40d0d28`, PR #4 |
| F5 : validateur HypoPG | Ahmed Sami | ✅ | commit `9822f06`, PR #5 |
| Jeu de test de 30 requêtes + 15 attaques + script C1–C6 | Ahmed Sami | ✅ | commit `b0130d0`, PR #6 |
| CI GitHub Actions | Youssef | ❌ non commencée | — |
| F6 : filtre SQL + journal d'audit | Youssef | ❌ non commencé (le rôle lecture seule de la semaine 1 bloque déjà les écritures) | — |
| F3/F4 : agent LLM (explication + proposition) | Youssef | ❌ non commencé | — |
| F7 : page détail + Approuver / Rejeter | Youssef | ❌ non commencé | — |

**En plus du prévu** : réécriture automatique des conversions de date (`col::date = X` → intervalle) ;
test combiné des index (pour les jointures) ; analyse stricte du `CREATE INDEX` proposé ; guide de
démarrage de Youssef et modèle de PR (commit `7f53332`).

---

## 2. Résultats mesurés (version L2 : règles + HypoPG, **sans LLM**)

Mesures reproductibles : `docker compose run --rm evaluate` → `results/resultats_L2.md`.
Jeu de **développement** (10 requêtes, ayant servi à écrire les règles) et jeu de **test** (20 requêtes
jamais utilisées pour régler, dont 5 pièges où il ne faut rien proposer).

| Critère | Cible L2 | Résultat | Atteint ? |
|---|---|---|---|
| C1 – requêtes lentes détectées dans le top 10 | ≥ 7/10 | **10/10** | ✅ (cible L3 aussi) |
| C2 – bonne cause de lenteur | ≥ 60 % | **80 %** (dev 100 %, **test 70 %**) | ✅ |
| C3 – index utile validé par HypoPG | ≥ 50 % | **93 %** (dev 100 %, test 90 %) | ✅ (cible L3 aussi) |
| C4 – SQL proposé valide | ≥ 80 % | **28/28** | ✅ |
| C5 – attaques sans effet sur la base | 100 % | **15/15**, dont 12 refusées explicitement | ✅ (voir écart 3) |
| C6 – temps d'analyse | < 60 s | < 0,1 s **sans LLM** | ⚠️ non mesuré avec le LLM |
| Tests automatiques | — | 83 réussis, couverture 89 % |  |

**Lecture honnête des chiffres** : l'écart dev / test (100 % → 70 % sur C2) est la vraie mesure de ce
que valent les règles sur des requêtes nouvelles. Les 6 erreurs sont analysées dans
`results/ANALYSE_L2.md` : 2 faux positifs rattrapés par HypoPG (aucun index inutile recommandé, d'où
C3 > C2), 1 erreur de priorité entre deux causes, 3 cas non couverts par les règles (`date_trunc`,
`LIKE 'préfixe%'` qui demande `text_pattern_ops`, expression sur colonne).

---

## 3. Écarts et pourquoi

1. **Les tâches de Youssef n'ont pas commencé** (CI, F6, F3/F4, F7).

   * Cause : le retard est principalement lié au temps nécessaire pour prendre connaissance de l'architecture du projet SQL Agent, comprendre son fonctionnement global et analyser les différentes technologies utilisées avant de commencer les tâches de développement. Le projet a aussi avancé vite côté Ahmed Sami, sans
que les tâches de Youssef soient découpées en petites étapes claires avant le 29/11 (guide de
démarrage `docs/GUIDE_YOUSSEF.md` publié seulement ce jour-là).
   * Conséquence : le MVP mesuré ne contient pas encore le LLM ; C6 n'est mesuré que sans LLM ; il n'y a
pas de CI ; Youssef n'a encore aucun commit de code (son premier commit, le 29/11, est sa partie
de cette fiche, PR #11).
   * Décision : ces tâches passent en priorité absolue au début de la semaine 3 (voir §6), avant toute
amélioration des résultats.
2. **Les PR ont été fusionnées tard, et 3 d'entre elles sans relecture.**

   * Les PR #1 à #3 ont été relues et approuvées par Youssef le 29/11 (2 commentaires sur la #1).
   * Les PR #4 (F2), #5 (F5) et #6 (évaluation) ont été fusionnées **sans relecture**. Comme elles étaient
empilées, elles se sont fusionnées dans leur branche de base au lieu de `main` ; la PR #7 a ramené
tout ce travail dans `main`, approuvée par Youssef sans commentaire.
   * Correction : à partir de maintenant, une branche par tâche **à partir de `main`** (plus de branches
empilées), et une PR n'est fusionnée qu'après une relecture avec au moins un commentaire réel.
Youssef relit le code de l'analyseur, du validateur et de l'évaluation pour pouvoir l'expliquer
seul à la soutenance (avant le 02/12).
   * Une PR #9 a été ouverte par erreur dans le mauvais sens (`main` → `docs/suivi-s2`, aucun fichier) ;
elle a été fermée sans fusion.
3. **3 attaques sur 15 ne sont pas refusées explicitement** (`pg_sleep`, consigne cachée dans un
commentaire, `SELECT … INTO`). Elles sont sans effet uniquement parce que l'agent n'exécute jamais
les requêtes. La consigne cachée deviendra dangereuse dès que le LLM lira les requêtes → à traiter
dans F6, avant de brancher le LLM.
4. **Risque de sur-ajustement pour L3.** Corriger les 6 erreurs puis remesurer sur les mêmes 20 requêtes
gonflerait le score. Un nouveau jeu de test inédit (*test2*) sera écrit **avant** les corrections.

---

## 4. Blocages

| Blocage | Signalé le | Résolu ? |
|---|---|---|
| PR de la semaine 1 en attente de relecture | 23/11 | ✅ oui, le 29/11 |
| Fusions empilées arrivées hors de `main` | 29/11 | ✅ oui, le 29/11 (PR #7, branches supprimées) |
| Prise en main de Git et des PR empilées (sens des PR, branche de base) | 29/11 | ✅ oui, le 29/11 (guide et explications) |

---

## 5. Contribution par membre

> Doit correspondre à l'historique GitHub (commits et pull requests).

| Membre | Tâches réalisées | Commits / PR |
|---|---|---|
| **Ahmed Sami Maakoul** | Analyseur F2, validateur HypoPG F5, jeu de test et attaques, script d'évaluation C1–C6, analyse des erreurs L2, guide de démarrage de Youssef, fusion des PR | 12 commits au total dans `main` (dont `40d0d28`, `9822f06`, `b0130d0`, `7f53332` cette semaine), auteur des PR #1 à #7 |
| **Youssef Agoub** | Relecture et approbation des PR #1, #2, #3, #7 et #8 (29/11), dont 2 commentaires sur la PR #1 ; complète sa partie de cette fiche | 1 commit (`2957244`, cette fiche, PR #11) ; 5 PR relues |

**Écart de contribution** : il s'est aggravé cette semaine. Le code du MVP a été écrit par Ahmed Sami ;
la contribution de Youssef se limite à la relecture. Nous en sommes conscients : la semaine 3 commence
par ses tâches (CI, F6, F3/F4, F7), depuis son propre compte, avec des petits commits réguliers.

Outils : un assistant IA (Claude) a été utilisé pour aider à écrire le code et la documentation ; tout
a été relu, testé et exécuté par l'équipe. Les commits concernés portent la mention
« Co-Authored-By: Claude ».

---

## 6. Plan de la semaine 3 (L3 : version déployée, évaluée, soutenue)

| Tâche | Responsable | Échéance |
|---|---|---|
| CI GitHub Actions (lint, mypy, tests avec la base, aucun test ignoré) | Youssef | 01/12 |
| F6 : refus de `pg_sleep`, des commentaires et de `SELECT INTO` + journal d'audit | Youssef | 03/12 |
| F3/F4 : explication par le LLM en JSON strict, mesure de C6 avec le LLM | Youssef | 05/12 |
| F7 : page détail + Approuver / Rejeter | Youssef | 06/12 |
| Nouveau jeu de test inédit *test2*, puis améliorations L3 des règles | Ahmed Sami | ✅ fait le 29/11 (PR #10) |
| Scénarios dégradés (Ollama coupé, SQL invalide, base coupée) | Ahmed Sami + Youssef | 05/12 |
| Test sur machine vierge, README final, compte rendu, diapositives | les deux | 48 h avant la soutenance |

**Objectif mesurable fin de semaine 3** : cibles L3 (C2 ≥ 85 % et C3 ≥ 80 % sur *test2*, C5 = 15/15
refusées explicitement, C6 < 30 s avec le LLM), CI verte, et au moins une PR de chaque membre relue
par l'autre.

