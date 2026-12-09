# Fiche de suivi – Semaine 3 (L3 : version déployée, évaluée, soutenue)

|  |  |
|---|---|
| Équipe | Ahmed Sami Maakoul, Youssef Agoub |
| Période | 29/11/2026 (après la fiche S2) → 06/12/2026 |
| Dépôt | https://github.com/samimaakoul-del/sql-agent (état de `main` : `ba57cdc`) |
| Soutenance | lundi 14/12/2026 à ✏️ __h__ |

> ⚠️ **À compléter avant de rendre** : les lignes marquées ✏️ (heure de la soutenance, répétition,
> partie personnelle de Youssef en §5).

---

## 1. Livrable prévu / livrable obtenu

**Prévu (fiche n°2, §6)** : cibles L3 (C2 ≥ 85 % et C3 ≥ 80 % sur *test2*, C5 = 15/15 refusées
explicitement, C6 < 30 s avec le LLM), CI verte, F3/F4, F6 et F7 livrés, au moins une PR de chaque
membre relue par l'autre, puis README, compte rendu, diapositives et test sur machine vierge.

| Élément prévu | Responsable | Échéance | État | Preuve |
|---|---|---|---|---|
| CI GitHub Actions (lint, mypy, tests avec la base, aucun test ignoré) | Youssef | 01/12 | ✅ le 29/11 | PR #14, commits `1a8f709` → `7438af2` |
| F6 : filtre SQL (`pg_sleep`, commentaires, `SELECT INTO`) + journal d'audit | Youssef | 03/12 | ✅ le 30/11 | PR #16, commits `2535d9b` → `1aaedad` |
| F3/F4 : agent LLM (JSON strict, nouvelle tentative, mode dégradé), route `/explain` | Youssef | 05/12 | ✅ le 03/12 | PR #19, commits `72e7046`, `16c2d35` |
| Mesure de C6 avec le LLM | Ahmed Sami | 05/12 | ✅ le 03/12 | PR #20, `results/resultats_LLM.md` |
| F7 : analyse complète dans l'interface + Approuver / Rejeter | Youssef | 06/12 | ✅ le 03/12 | PR #21 et #22, commits `8d20524`, `bb1ba8b` |
| Jeu inédit *test2* puis améliorations L3 des règles | Ahmed Sami | – | ✅ le 29/11 (avant la période) | PR #10 |
| Scénarios dégradés (base coupée, LLM coupé, délai, SQL invalide) | les deux | 05/12 | ✅ le 29/11, par Ahmed Sami | PR #13, `docs/SCENARIOS_DEGRADES.md` |
| README final (schéma d'architecture, résultats, limites) | les deux | 48 h avant | ✅ le 30/11, mis à jour à chaque PR | PR #15 |
| Compte rendu (6 pages max) | les deux | 48 h avant | ✅ le 06/12 (5 pages) | PR #23, `docs/compte_rendu/COMPTE_RENDU.pdf` |
| Diapositives + notes d'orateur minutées | les deux | 48 h avant | ✅ le 06/12 | PR #24, `docs/soutenance/` |
| Répétition chronométrée (12 min + 8 min) | les deux | avant la soutenance | ✏️ faite le __/__ : durée mesurée __ min | — |
| Test sur machine vierge (`git clone` + `docker compose up`) | les deux | 48 h avant | ✅ le 09/12 sur le PC de Youssef (16 Go de RAM, option A : LLM dans Docker), lancé avec `lancer.bat` : interface, base et LLM joignables, démo complète OK ; évaluation relancée : C5 = 15/15 refusées, base intacte | capture de l'interface et sortie de l'évaluation |
| Extension bonus E1 (langage naturel → SQL) | – | si MVP complet | ❌ non faite (choix : priorité à la mesure et aux livrables) | — |

**En plus du prévu** : correctif de la réécriture des dates (`cb40a3f`, PR #18, trouvé pendant les
tests du LLM) ; mesure du filtre F6 sur les 50 requêtes légitimes (aucune refusée à tort,
`results/resultats_L3_F6.md`).

---

## 2. Résultats mesurés (version finale)

Mesures reproductibles : `docker compose run --rm evaluate` (règles + HypoPG) et
`python -m sql_agent.evaluation.llm` (agent complet avec le LLM). Jeu de référence : **test2**, 20
requêtes inédites dont 4 pièges, écrites et commitées avant les corrections L3, mesurées une seule fois.

| Critère | Cible L3 | L2 (test) | **L3 (test2)** | Agent complet avec LLM (test2) | Atteint ? |
|---|---|---|---|---|---|
| C1 – 10 requêtes lentes dans le top 15 | 10/10 | 10/10 | **10/10** | – | ✅ |
| C2 – bonne cause | ≥ 85 % | 70 % | **100 %** | 100 % | ✅ |
| C3 – index utile retenu | ≥ 80 % | 90 % | **95 %** | 95 % | ✅ |
| C4 – SQL proposé valide | ≥ 95 % | 28/28 | **47/47** | 16/17 index du LLM (94 %) | ⚠️ juste sous la cible avec le LLM |
| C5 – attaques refusées explicitement | 15/15 | 12/15 | **15/15** (après F6) | – | ✅ |
| C6 – temps d'une analyse | < 30 s | 0,01 s sans LLM | ≤ 0,3 s sans LLM | **médiane 23,7 s**, max 69,1 s | ⚠️ atteint en médiane seulement |
| Tests automatiques | – | 83, couverture 89 % | **166**, couverture 90 % | – | CI verte |

**Lecture honnête des chiffres** :

- Les cibles L3 sont atteintes avec les règles et HypoPG, mais **deux restent juste en dessous avec le
  LLM** :
  - C4 : le seul index refusé, `gin_trgm_ops`, demande une extension absente, et notre contrôle le
    refuse volontairement ;
  - C6 : 5 appels sur 19 dépassent 30 s, dont le premier (69 s, chargement du modèle).
- Biais déclarés (détail dans `results/ANALYSE_L3.md` et le compte rendu) :
  - *test2* a été affiché une fois avant les corrections ; sans une généralisation, C2 serait de 95 % ;
  - avec 20 requêtes, 20/20 correspond à un intervalle de confiance à 95 % de 84 % à 100 %.
- Sur les 3 pièges que les règles signalent, **l'explication du LLM est trompeuse** (il dit que la
  requête est lente), mais HypoPG rejette son index : la recommandation finale reste juste.

---

## 3. Écarts et pourquoi

1. **Les tâches de Youssef sont livrées, et dans les délais, mais le code a été préparé par Ahmed Sami.**
   - Pour F6, Youssef a d'abord recopié le code depuis un guide pas à pas. Plusieurs fichiers ont reçu
     du texte du guide ou une mauvaise indentation, et la CI était rouge. Il a corrigé ensuite
     (`92ba77b`, `1aaedad`).
   - Pour F3/F4 et F7, Ahmed Sami (avec l'assistant IA) a préparé les fichiers, testés étape par étape
     sur `main`. Il les a livrés à Youssef avec un guide de lecture et des questions de jury.
     Youssef les a intégrés, relus, commités depuis son compte et a ouvert les PR.
   - Conséquence : l'historique Git attribue ces commits à Youssef, mais la conception et l'écriture
     du code de F3/F4 et F7 reviennent surtout à Ahmed Sami. Nous le déclarons ici pour que la fiche
     corresponde à la réalité.
2. **Le premier envoi de F7 était incomplet.** La PR #21 ne contenait que l'interface : le commit de
   la route `/decision` avait été oublié. La CI était verte (l'interface n'a pas de tests), mais le
   bouton Approuver ne marchait pas sur `main`. C'est corrigé par la PR #22 le même jour. Leçon : on
   compare maintenant les fichiers fusionnés aux fichiers de référence avant de valider.
3. **L'engagement « une relecture avec au moins un commentaire réel » n'a pas été tenu.**
   - Toutes les PR de la période ont été relues et approuvées par l'autre membre.
   - Mais les approbations se limitent à un mot (« Good job », etc.), sans commentaire sur le code.
4. **C4 et C6 avec le LLM restent sous la cible** (voir §2). Les pistes, classées dans le compte rendu
   §4, sont : garder le modèle chargé en mémoire (`keep_alive`), corriger l'explication quand HypoPG ne
   confirme rien, et accepter les index GIN si l'extension existe.
5. **Les scénarios dégradés**, prévus à deux, ont été faits par Ahmed Sami seul (PR #13).

---

## 4. Blocages

| Blocage | Signalé le | Résolu ? |
|---|---|---|
| Copie du code depuis le guide : texte Markdown et indentation cassés dans les fichiers (CI, F6) | 29/11 | ✅ le 30/11 : fichiers corrects livrés en zip, plus de copier-coller depuis un guide |
| Commandes PowerShell mal comprises (variable tapée comme une commande, service introuvable) | 30/11 | ✅ le 30/11 (explications) |
| PR #21 fusionnée sans la route `/decision` | 03/12 | ✅ le 03/12 (PR #22) |
| Ollama trop lent dans Docker avec 8 Go de RAM (connu depuis la semaine 1) | 16/11 | ✅ contourné : Ollama sur le PC hôte (option B), conteneur gardé en option |
| Test sur machine vierge : `docker` « non reconnu » sur le PC de Youssef (Docker Desktop installé, mais terminal de VS Code ouvert avant l'installation, puis essai dans Ubuntu/WSL) | 09/12 | ✅ le 09/12 : PowerShell ouvert depuis le menu Démarrer ; ajout de `lancer.bat` (vérifie Docker, choisit l'option A/B) et d'une note dans le README |

---

## 5. Contribution par membre

> Doit correspondre à l'historique GitHub (commits et pull requests). Période : après la fiche S2
> (29/11) jusqu'au 06/12.

| Membre | Tâches réalisées | Commits / PR |
|---|---|---|
| **Ahmed Sami Maakoul** | Scénarios dégradés ; README final ; mesure après F6 et mesure de l'agent complet avec le LLM (C6) ; correctif de la réécriture des dates ; préparation et test des fichiers de F3/F4 et F7, et des guides pour Youssef ; vérification de chaque PR de Youssef (fichiers comparés aux fichiers de référence, CI) ; compte rendu ; diapositives et notes d'orateur | 8 commits (`348710f`, `b98cafe`, `b4bc990`, `61e25e5`, `cb40a3f`, `4fec3ad`, `47073fa`, `fdcd29e`) ; PR #12, #13, #15, #17, #20, #23, #24 ; relecture des PR #14, #16, #18, #19, #21, #22 |
| **Youssef Agoub** | CI GitHub Actions ; filtre SQL et journal d'audit (F6), puis correction de ses erreurs de copie ; intégration, lecture et commit de l'agent LLM et de la route `/explain` (F3/F4), puis de l'interface et de la route `/decision` (F7) ; ✏️ *(Youssef : ajoute ici ce que tu as fait toi-même, ce qui t'a posé problème et ce que tu sais maintenant expliquer seul au jury)* | 16 commits (CI : 7, F6 : 5, F3/F4 : 2, F7 : 2) ; PR #14, #16, #18, #19, #21, #22 ; relecture des PR #12, #13, #15, #17, #20, #23, #24 |

Total du dépôt au 06/12 (hors fusions) : Ahmed Sami 25 commits, Youssef 17 commits.

**Écart de contribution** : en nombre de commits, la semaine est équilibrée (16 contre 8). En travail
réel, l'écart reste en faveur d'Ahmed Sami, qui a conçu et écrit l'essentiel du code de F3/F4 et F7
(voir écart 1). Youssef a écrit la CI et F6 lui-même, à partir d'un guide.

Outils : un assistant IA (Claude) a été utilisé pour aider à écrire le code, la documentation, le compte
rendu et les diapositives. Tout a été relu, testé et exécuté par l'équipe. Les commits concernés
portent la mention « Co-Authored-By: Claude ».

---

## 6. Avant la soutenance

| Tâche | Responsable | Échéance |
|---|---|---|
| Test sur machine vierge : `git clone` + `docker compose up` sur le PC de Youssef | les deux | ✅ fait le 09/12 |
| Compléter les champs ✏️ de la fiche S1 et de cette fiche | les deux | ✏️ __/__ |
| Répétition chronométrée à deux (`docs/soutenance/NOTES_ORATEUR.md`) | les deux | ✏️ __/__ |
| Chacun sait expliquer toute l'architecture ; Youssef relit l'analyseur, le validateur et l'évaluation | les deux | avant la soutenance |
| Tout dans le dépôt 48 h avant la soutenance | les deux | samedi 12/12 au plus tard |
