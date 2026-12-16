"""Mini-LLM « maison » : un petit modèle de langage entraîné par l'équipe, de zéro.

Il fait la même tâche que le LLM d'Ollama dans l'agent : à partir de la requête, de la
cause trouvée par les règles et du schéma des tables, il écrit les index à proposer et
une courte explication en français. Il sert de point de comparaison avec qwen2.5-coder
(demande du jury) : voir docs/MINI_LLM.md.

- data.py      : génère le jeu d'entraînement synthétique (sans aucune requête de test2) ;
- format.py    : texte d'entrée et de sortie du modèle, partagé par l'entraînement et l'API ;
- train.py     : entraînement avec PyTorch (outil de développement, pas dans l'image Docker) ;
- inference.py : génération avec numpy seulement (c'est ce qu'utilise l'API).
"""
