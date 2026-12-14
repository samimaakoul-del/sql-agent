# Soutenance – notes d'orateur et minutage

20 minutes : **12 min de présentation avec démo en direct**, puis **8 min de questions**.
Minutage prévu : environ **11 min 20** (dont 5 min de démo), soit 40 s de marge.
Diapositives : [DIAPOSITIVES.pptx](DIAPOSITIVES.pptx) (PowerPoint, notes incluses) ou [DIAPOSITIVES.pdf](DIAPOSITIVES.pdf). Chacun répond seul à au moins une question (S4).

## Avant la séance (checklist)

- [ ] `docker compose up -d` sur le PC de démo, puis vérifier http://localhost:8501 (barre latérale : base et LLM joignables).
- [ ] Ollama lancé, puis **une première analyse** pour charger le modèle (le 1er appel prend ~60 s).
- [ ] Onglets prêts : interface (8501) et documentation de l'API (http://localhost:8000/docs) en secours.
- [ ] Requêtes à coller prêtes dans un bloc-notes : `DROP TABLE orders` et une requête déjà rapide (`SELECT * FROM orders WHERE id = 42`).
- [ ] Répétition chronométrée faite au moins une fois à deux.

## Déroulé

### 1. Un agent qui repère, explique et corrige les requêtes SQL lentes

[Sami — 20 s] Bonjour. Nous allons vous montrer un agent qui aide développeurs et DBA face aux requêtes SQL lentes. Sa promesse tient en une phrase : il propose, mais il ne touche jamais à la base. Plan : le problème, l’architecture, une démo en direct, puis nos résultats mesurés et nos limites.

### 2. Une requête lente coûte cher, et la corriger peut casser la prod

[Sami — 40 s] Développeurs et DBA ont deux difficultés : trouver les requêtes qui coûtent le plus, puis comprendre un plan EXPLAIN. La tension est double. Performance contre risque : ajouter un index aide en lecture, mais verrouille, prend de la place et ralentit les écritures. Automatisation contre contrôle humain : un agent qui agit seul sur la prod, personne n’en veut. D’où notre question : comment aider sans abîmer la base ? Quatre sous-questions guident tout le projet : détecter, expliquer, proposer, protéger.

### 3. Une API = l’agent, entourée de garde-fous

[Sami — 50 s] Tout tient dans Docker Compose. L’utilisateur ne parle qu’à l’interface Streamlit, qui ne parle qu’à l’API : elle n’a même pas le mot de passe de la base. L’API, c’est l’agent : six modules, un par fonction du cadrage. À droite, PostgreSQL 16 avec deux extensions : pg_stat_statements pour mesurer, HypoPG pour tester des index sans les créer. L’agent s’y connecte avec un rôle en lecture seule, avec un délai maximum de 30 secondes. Le LLM tourne en local avec Ollama : rien ne sort du réseau. Trois barrières : le filtre, le rôle, le journal.

### 4. Six étapes, et rien n’est jamais exécuté

[Youssef — 50 s] Voici ce qui se passe quand on analyse une requête. Un : on part du top pg_stat_statements. Deux : le filtre vérifie que c’est une seule lecture ; un DROP ou un pg_sleep est refusé et journalisé. Trois : EXPLAIN avec GENERIC_PLAN calcule le plan sans exécuter la requête, et les règles trouvent la cause. Quatre : seulement si les règles voient un problème, le LLM reçoit la cause et le vrai schéma des tables, pour ne pas inventer de colonnes ; il répond en JSON. Cinq : chaque index est testé comme index hypothétique ; sous 30 % de gain, il est rejeté. Six : un humain approuve, c’est tracé, et l’index n’est jamais créé par l’agent. Passons à la démo.

### 5. L’application tourne dans Docker, sur ce PC

[Youssef pilote, Sami commente — 5 min, à 3 min 30 du début] Avant la séance : docker compose up -d, puis une première analyse pour charger le modèle. 1. Montrer la barre latérale : base et LLM joignables. 2. Le top des requêtes, classé par temps total. 3. Choisir SELECT * FROM orders WHERE customer_id = $1, cliquer Analyser : pendant les ~20 s du LLM, expliquer qu’il reçoit le schéma réel. Montrer la cause, l’explication, le tableau HypoPG (−99,7 %, 29 Mo). 4. Approuver avec un commentaire, ouvrir le journal d’audit : la ligne « décision humaine ». Insister : l’index n’est pas créé. 5. Coller DROP TABLE orders : refus 422, et la ligne de refus dans le journal. 6. Coller une requête déjà rapide (par exemple un SELECT par clé primaire) : réponse immédiate, rien à créer. Si quelque chose plante : ne pas paniquer, montrer /docs de l’API ou le mode dégradé.

### 6. Chaque choix contre une alternative écartée

[Sami — 40 s] Chaque choix a été fait contre une alternative, et la mesure nous a dit s’il était bon. HypoPG est la raison du choix de PostgreSQL : c’est ce qui permet de tester sans créer. EXPLAIN sans ANALYZE : la requête n’est jamais exécutée, c’est pour ça qu’une attaque pg_sleep reste sans effet. Règles plus LLM : les règles trouvent 20 causes sur 20 ; le LLM seul, sur les requêtes pièges, affirme qu’elles sont lentes. Le LLM local garde le schéma privé, au prix de 24 secondes. Enfin, la vraie barrière n’est pas le filtre, c’est le rôle en lecture seule.

### 7. Toutes les cibles atteintes sans LLM, deux justes en dessous avec

[Sami — 50 s] Comment on mesure : 50 requêtes annotées par nous avant de passer dans l’outil, dont des pièges, des requêtes déjà correctes. La mesure de référence est test2 : 20 requêtes écrites avant nos corrections et mesurées une seule fois, pour ne pas tricher. Résultat : détection 10 sur 10, bonne cause 20 sur 20, bon index 19 sur 20, 15 attaques sur 15 refusées. En orange, ce qui est honnêtement sous la cible avec le LLM : 16 index valides sur 17, et un temps médian de 24 secondes mais un maximum de 69.

### 8. Les erreurs de L2 analysées, puis corrigées

[Sami — 50 s] En L2, sur 20 requêtes nouvelles, on trouvait la bonne cause 7 fois sur 10. On a classé les 6 erreurs par type, et planifié 5 corrections par écrit. Exemple : sur une requête piège, les règles voyaient un problème que HypoPG ne confirmait pas ; maintenant la cause doit être confirmée par la mesure. Pour mesurer honnêtement, on a écrit 20 requêtes inédites avant de corriger : de 75 % on passe à 100 % sur la bonne cause. Il reste deux échecs, et dans les deux cas l’agent ne recommande rien plutôt que quelque chose de faux. Biais déclaré dans le compte rendu : sans une généralisation, ce serait 95 %.

### 9. Le LLM explique bien, mais il est lent et parfois trompeur

[Youssef — 50 s] Avec le vrai LLM, sur processeur, une analyse prend 24 secondes en médiane. La cible de 30 secondes est atteinte en médiane, pas à chaque appel : cinq appels sur dix-neuf la dépassent. Le premier, 69 secondes, c’est le chargement du modèle. Deuxième constat honnête : sur trois requêtes pièges, le LLM affirme que la requête est lente et propose un index. HypoPG mesure moins de 30 % de gain et le rejette : la recommandation finale est juste, mais le texte est trompeur. C’est pour ça que le LLM n’a jamais le dernier mot. Ses index sont ceux des règles ; ce qu’il apporte vraiment, c’est l’explication en français.

### 10. Ce qu’on corrigerait en premier

[Sami et Youssef — 30 s] Nos limites, précisément : 20 requêtes, c’est peu ; 20 sur 20 veut dire entre 84 et 100 % avec 95 % de confiance. Les requêtes sont les nôtres, sur une base simple. HypoPG donne des coûts estimés. Et il n’y a pas d’authentification : on trace la décision, pas la personne. Les pistes sont classées par priorité : d’abord garder le modèle chargé et corriger l’explication quand la mesure ne confirme rien, c’est peu d’effort pour régler nos deux défauts visibles. Ensuite la traçabilité, puis un jeu de requêtes réelles.

### 11. Merci. Vos questions ?

[8 min de questions] Règle de la grille : chacun répond seul à au moins une question. Répartition indicative : Sami prend la base, les règles, HypoPG et la méthode de mesure ; Youssef prend le LLM, les garde-fous, l’interface et la CI. Mais chacun doit pouvoir expliquer toute l’architecture. Questions probables : pourquoi ne pas créer l’index directement ? Pourquoi HypoPG plutôt qu’un vrai index sur une copie ? Que se passe-t-il si Ollama tombe ? Comment savez-vous que test2 n’est pas biaisé ? Pourquoi le LLM n’est appelé que si les règles voient un problème ? Que fait le filtre contre une injection dans un commentaire ?
