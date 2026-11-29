## Ce que fait cette PR

<!-- Fonctionnalité de la fiche de cadrage (F1–F7) et étape de la feuille de route. -->

## Comment tester

```bash
docker compose up -d --build
pytest
```

## Vérifications

- [ ] `ruff check .`, `mypy src` et `pytest` sont verts (aucun test d'intégration ignoré)
- [ ] Les nouveaux comportements ont des tests
- [ ] Rien n'écrit dans la base (lecture seule, index hypothétiques uniquement)
- [ ] La documentation (README, fiche) est à jour si besoin

## Relecture

<!-- Le relecteur laisse au moins un commentaire réel avant d'approuver. -->
