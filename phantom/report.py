"""Rapport final d'une exécution : réussites, échecs, réparations et limites."""
from . import db

STATUS_LABELS = {
    "success": "RÉUSSIE", "failed": "ÉCHEC", "blocked": "BLOQUÉE", "unverified": "NON VÉRIFIÉE",
    "error": "ERREUR", "running": "EN COURS",
}

LIMITS = [
    "Isolation au niveau processus (sous-processus, environnement réduit, délai, réseau limité à localhost) — pas un conteneur.",
    "Réparation par similarité de libellés (heuristique) : seuls les sélecteurs sont corrigés, jamais les résultats attendus.",
    "Analyse des missions par motifs de phrases en français : les formulations non prévues sont refusées.",
    "Sites locaux de démonstration uniquement ; pas de captcha, d'authentification ni de site tiers.",
]


def run_report_text(run_id: int) -> str:
    run = db.get_run(run_id)
    if not run:
        return f"Exécution {run_id} introuvable."
    mission = db.get_mission(run["mission_id"])
    lines = [
        f"=== Exécution #{run['id']} — mission #{run['mission_id']} — site {run['site_version']} ===",
        f"Mission : {mission['text']}",
        f"Statut  : {STATUS_LABELS.get(run['status'], run['status'])} — {run['summary'] or ''}",
        f"Approbation des actions destructives : {'oui' if run['approved'] else 'non'}",
    ]
    for a in run["attempts"]:
        lines.append(f"\n-- Tentative {a['n']} : {a['passed']} réussi(s), {a['failed']} échoué(s), "
                     f"{'exécutée' if a['executed'] else 'NON exécutée'}, {a['duration']} s")
        if a["repair"]:
            for ch in a["repair"]["changes"]:
                lines.append(f"   correction étape {ch['step']} « {ch['target']} » : {ch['old']} -> {ch['new']} "
                             f"(confiance {ch['score']}, {ch['why']})")
        for t in a["tests"]:
            mark = "OK " if t["outcome"] == "passed" else "KO "
            msg = f" — {t['message'].splitlines()[0][:160]}" if t["message"] else ""
            lines.append(f"   [{mark}] {t['name']}{msg}")
    unresolved = [e for e in run["errors"] if not e["resolved"]]
    final_id = run["attempts"][-1]["id"] if run["attempts"] else None
    final_errors = [e for e in unresolved if e["attempt_id"] in (None, final_id)]
    lines.append(f"\nErreurs non résolues ({len(final_errors)}) :")
    lines += [f"   - [{e['kind']}] {e['message'].splitlines()[0][:200]}" for e in final_errors] or ["   (aucune)"]
    lines.append("\nLimites :")
    lines += [f"   - {lim}" for lim in LIMITS]
    return "\n".join(lines)


def stats_text() -> str:
    s = db.stats()
    rate = "n/a" if s["success_rate"] is None else f"{s['success_rate']:.0%}"
    lines = [f"Exécutions : {s['total_runs']} — taux de réussite : {rate} — détail : {s['by_status']}",
             f"Exécutions sans fin enregistrée (en cours ou interrompues, hors du taux) : {s['unfinished']}",
             f"Erreurs non résolues (dernière exécution de chaque mission) : {len(s['unresolved'])}"]
    lines += [f"   - mission #{e['mission_id']} ({e['site_version']}) [{e['kind']}] {e['message'].splitlines()[0][:160]}"
              for e in s["unresolved"]]
    return "\n".join(lines)
