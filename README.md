# PHANTOM — prototype V1

Transforme une tâche web répétitive (décrite en français) en automatisation **testée**, qui
détecte ses propres échecs, tente de réparer ce qui peut l'être et **signale le reste**.

## Installation (Windows, PowerShell)

```powershell
cd C:\Users\HP\projects\phantom
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.lock.txt   # versions exactes
.\.venv\Scripts\python.exe -m playwright install chromium
```

## Lancement

```powershell
.\.venv\Scripts\python.exe -m phantom serve                 # interface : http://127.0.0.1:8765
.\.venv\Scripts\python.exe -m phantom demo                  # scénario complet en ligne de commande
.\.venv\Scripts\python.exe -m phantom run "Ouvrir /devis.html, ..." --site v1
.\.venv\Scripts\python.exe -m phantom rerun 1 --site v2     # ré-exécuter la mission 1 sur le site refondu
.\.venv\Scripts\python.exe -m phantom report                # taux de réussite + erreurs non résolues
.\.venv\Scripts\python.exe -m phantom report 3              # rapport détaillé de l'exécution 3
.\.venv\Scripts\python.exe -m pytest                        # tests du projet (≈ 1 min, lance Chromium)
.\.venv\Scripts\python.exe -m pytest -m "not e2e"           # tests rapides uniquement
```

Données : `var/phantom.db` (SQLite) et `var/runs/run_XXXX/attempt_N/` (plan, test généré,
junit.xml, journal des étapes, captures). `PHANTOM_HOME` permet de changer ce dossier.

## Scénario de démonstration

Site local `demo_site/` servi sur 127.0.0.1 (port aléatoire), en trois versions :

| Site | Situation | Résultat attendu de PHANTOM |
|------|-----------|-----------------------------|
| v1 | site d'origine | enregistre les sélecteurs, 3/3 tests réussis |
| v2 | refonte : ids renommés, bouton « Envoyer ma demande » | échec, 5 sélecteurs corrigés, re-test réussi, plan mis à jour |
| v3 | régression : le message de confirmation est faux | échec **signalé**, non « réparé » (les attendus ne sont jamais modifiés) |

Mission « Supprimer mon compte » : bloquée sans approbation (rien n'est exécuté), réussie avec.

## Fonctionnement

```
mission (texte) ─► mission.py : plan JSON (étapes + résultats attendus), refus des phrases non comprises
                 ─► testgen.py : test_mission.py (un test par résultat attendu, valeurs en clair)
                 ─► sandbox.py : sous-processus pytest isolé ─► executor.py (Chromium, réseau localhost)
                 ─► junit.xml = seule source de vérité des résultats
                 ─► repair.py : nouveaux sélecteurs depuis l'instantané HTML de l'échec
                 ─► boucle bornée (≤ 5 tentatives, défaut 3), tout est enregistré dans SQLite
```

## Garde-fous

- **Rien n'est déclaré réussi sans exécution** : statut calculé uniquement depuis `junit.xml` ;
  si l'automatisation échoue, les tests d'attendus échouent (« non vérifiable »), ils ne sont pas ignorés.
  Une mission sans résultat attendu finit en « non vérifiée », jamais en « réussie ».
- **Actions destructives** (supprimer, payer, virement, delete, buy…) : détectées à l'analyse
  (exécution refusée sans approbation) **et** à l'exécution, sur le texte réel de l'élément avant
  chaque clic (protège contre une réparation qui viserait le mauvais bouton).
- **Réparation limitée au « comment »** : seuls les sélecteurs changent ; actions, valeurs et attendus
  sont figés (vérifié par le code). Une correction qui fait baisser le nombre de tests réussis est rejetée.
- **Bac à sable** : sous-processus, environnement réduit (pas de clés API), délai de 120 s,
  requêtes hors 127.0.0.1/localhost bloquées, fichier de test généré ne contenant que des littéraux.

## Dépannage

| Symptôme | Que faire |
|------|-----------|
| `Executable doesn't exist` | `.\.venv\Scripts\python.exe -m playwright install chromium` |
| Statut ERREUR, « délai dépassé » | Voir `var/runs/run_XXXX/attempt_N/pytest_output.txt` ; pytest et Chromium sont arrêtés ensemble après 120 s |
| « sans fin enregistrée » dans les statistiques | Exécution en cours ou PC éteint pendant une exécution : la relancer avec `rerun` |
| « Requête refusée » (403) | Ouvrir l'interface par `http://127.0.0.1:8765`, pas depuis un autre site ou nom d'hôte |

## Limites connues

Voir `TODO.md`. En particulier : l'isolation n'est pas un conteneur ; la réparation est
heuristique (similarité de libellés), sans IA ; l'analyse des missions repose sur des motifs de phrases.
