# PHANTOM — suivi

## Fait et vérifié (2026-10-22)

- [x] Structure du projet, venv Python 3.11, Playwright 1.64.1 + Chromium, pytest 9.1.1
- [x] Analyse de mission en français → plan (refus explicite des phrases non comprises)
- [x] Exécution Playwright avec enregistrement des sélecteurs à la première exécution
- [x] Génération de tests pytest avec résultats attendus explicites
- [x] Exécution en sous-processus isolé, résultats lus depuis junit.xml uniquement
- [x] Réparation des sélecteurs (échec + anticipation sur la même page), bornée, anti-régression
- [x] Garde-fous : approbation des actions destructives (analyse + exécution), réseau localhost
- [x] SQLite : missions (plan versionné), exécutions, tentatives, résultats de tests, erreurs
- [x] Rapport : CLI + interface web locale (taux de réussite, erreurs non résolues, limites)
- [x] 39 tests (`pytest`) : 34 unitaires + 5 bout-en-bout avec vrai Chromium — tous passent

## Restant (par priorité)

1. **Réparation par LLM (optionnelle)** : quand l'heuristique échoue, demander à Claude un sélecteur
   à partir de l'instantané ; garder les mêmes règles (sélecteurs seulement, re-test obligatoire).
   Le SDK `anthropic` est installé hors venv ; aucune clé `ANTHROPIC_API_KEY` n'est configurée.
2. **Analyse de mission par LLM** avec validation stricte du plan JSON (repli sur les motifs actuels).
3. **Isolation renforcée** : exécution dans un conteneur Docker (non vérifié sur ce poste).
4. **Exécutions planifiées** (surveillance) + alertes en cas d'échec.
5. Attendus plus riches : texte dans une zone précise, valeur d'un champ, nombre de lignes d'un tableau.
6. Approbation à l'étape (pause et demande dans l'interface) plutôt qu'au niveau de la mission.
7. Exécutions asynchrones dans l'interface (aujourd'hui la requête attend la fin, ~10–30 s).
8. Historique des taux de réussite par mission (courbe) et export du rapport.
