# Comparaison des moteurs de l'agent (jeu test2)

*Généré par `python -m sql_agent.evaluation.comparaison`. Méthode : docs/MINI_LLM.md.*

Le moteur n'est sollicité que si les règles voient un problème. « Réponses
utilisables » : réponses bien formées (sinon, nouvelle tentative puis repli sur les
règles). « Index proposés corrects » : les index écrits **par le modèle lui-même** sont
ceux de l'annotation. C2 et C3 concernent l'agent entier (règles + modèle + HypoPG).

| Moteur | Réponses utilisables | Index proposés corrects | Index proposés valides (C4) | C2 cause | C3 index retenu | Temps du modèle (médiane / max) |
|---|---|---|---|---|---|---|
| Mini-LLM non entraîné (poids aléatoires) | 0/19 | 0/19 | 0/0 | 20/20 | 19/20 | – |
| Mini-LLM maison (0,9 M paramètres, entraîné) | 19/19 | 15/19 | 20/20 | 20/20 | 19/20 | 0.6 s / 1.3 s |
| qwen2.5-coder:3b (Ollama) | 19/19 | 12/19 | 16/17 | 20/20 | 19/20 | 22.8 s / 59.0 s |
