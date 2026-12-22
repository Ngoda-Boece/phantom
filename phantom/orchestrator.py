"""Boucle principale : exécuter → tester → réparer → re-tester, avec limite stricte."""
import copy
import json
from pathlib import Path

from . import db, demo_server, repair, sandbox, testgen
from .mission import parse_mission

MAX_ATTEMPTS_LIMIT = 5


def create_mission(text: str) -> int:
    """Analyse puis enregistre la mission. Lève MissionParseError si elle n'est pas comprise."""
    return db.create_mission(text.strip(), parse_mission(text))


def _read_steps(workdir: Path) -> dict | None:
    p = workdir / "steps.json"
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None


def _record_live_selectors(plan: dict, steps_log: dict | None):
    """Conserve les sélecteurs résolus en direct par les étapes qui ont réussi (« enregistrement »)."""
    for entry in (steps_log or {}).get("steps", []):
        step = plan["steps"][entry["index"]]
        if entry["status"] == "ok" and entry.get("resolved_live") and not step.get("selector"):
            step["selector"] = entry["selector"]


def run_mission(mission_id: int, site_version: str = "v1", approved: bool = False, max_attempts: int = 3) -> int:
    mission = db.get_mission(mission_id)
    if mission is None:
        raise ValueError(f"Mission {mission_id} inconnue")
    max_attempts = max(1, min(int(max_attempts), MAX_ATTEMPTS_LIMIT))
    plan = copy.deepcopy(mission["plan"])
    run_id = db.create_run(mission_id, site_version, approved, max_attempts)
    try:
        return _run(mission, plan, run_id, mission_id, site_version, approved, max_attempts)
    except BaseException as exc:  # Ctrl+C compris : une exécution « en cours » sort des statistiques sans alerte
        db.add_error(run_id, None, "internal", f"{type(exc).__name__}: {exc}")
        db.finish_run(run_id, "error", "Exécution interrompue par une erreur interne : aucun résultat n'est déclaré réussi.")
        raise


def _run(mission: dict, plan: dict, run_id: int, mission_id: int, site_version: str, approved: bool,
         max_attempts: int) -> int:
    if site_version not in demo_server.SITE_VERSIONS:
        db.add_error(run_id, None, "config", f"Version de site inconnue : {site_version}")
        db.finish_run(run_id, "error", "Version de site inconnue.")
        return run_id

    if plan["requires_approval"] and not approved:
        reasons = " ; ".join(plan["approval_reasons"])
        db.add_error(run_id, None, "approval_required", f"Approbation requise : {reasons}")
        db.finish_run(run_id, "blocked", "Aucune action exécutée : la mission contient une action destructive non approuvée.")
        return run_id

    base_url = f"{demo_server.base_url()}{site_version}/"
    best: tuple[int, dict] | None = None
    repair_info = None
    result = steps_log = None
    status, summary = "failed", ""

    for n in range(1, max_attempts + 1):
        workdir = db.home() / "runs" / f"run_{run_id:04d}" / f"attempt_{n}"
        workdir.mkdir(parents=True, exist_ok=True)
        (workdir / "plan.json").write_text(json.dumps(plan, ensure_ascii=False, indent=2), encoding="utf-8")
        (workdir / "test_mission.py").write_text(testgen.generate(plan), encoding="utf-8")

        result = sandbox.run_tests(workdir, base_url, approved)
        steps_log = _read_steps(workdir)
        _record_live_selectors(plan, steps_log)
        attempt_id = db.add_attempt(run_id, n, plan, str(workdir), result, steps_log, repair_info,
                                    f"{result.passed}/{len(result.tests)} tests réussis")
        for t in result.tests:
            if t.outcome != "passed":
                db.add_error(run_id, attempt_id, f"test_{t.outcome}", t.message or "(sans message)", t.name)

        if not result.executed:
            why = "délai dépassé" if result.timed_out else "pytest n'a produit aucun rapport"
            db.add_error(run_id, attempt_id, "not_executed", f"Tests non exécutés ({why}). {result.output_tail[-500:]}")
            status, summary = "error", "Les tests n'ont pas pu être exécutés : aucun résultat n'est déclaré réussi."
            break

        if best is not None and result.passed < best[0]:
            db.add_error(run_id, attempt_id, "regression",
                         f"La correction a fait baisser les tests réussis ({best[0]} → {result.passed}) : correction rejetée.")
            plan = best[1]
            summary = "Correction rejetée car elle introduisait une régression."
            break
        best = (result.passed, copy.deepcopy(plan))

        if result.all_passed:
            status = "success" if plan["expectations"] else "unverified"
            summary = (f"Tous les tests réussis à la tentative {n}/{max_attempts}."
                       if plan["expectations"] else "Exécution sans erreur mais aucun résultat attendu à vérifier.")
            break

        blocked = next((s for s in (steps_log or {}).get("steps", []) if s["status"] == "blocked"), None)
        if blocked:
            db.add_error(run_id, attempt_id, "blocked", blocked.get("error", "action bloquée"))
            status, summary = "blocked", "Action bloquée par les garde-fous ; aucune réparation tentée."
            break

        if n == max_attempts:
            db.add_error(run_id, attempt_id, "max_attempts", f"Limite de {max_attempts} tentative(s) atteinte.")
            summary = f"Échec après {max_attempts} tentative(s)."
            break

        proposal = repair.propose(plan, steps_log, workdir)
        if not proposal.ok:
            db.add_error(run_id, attempt_id, "unrepairable", proposal.reason)
            summary = proposal.reason
            break
        plan = proposal.plan
        repair_info = {"changes": proposal.changes, "reason": proposal.reason}

    if result is not None and result.executed:
        db.resolve_errors(run_id, {t.name for t in result.tests if t.outcome == "passed"})
    if status == "success" and plan != mission["plan"]:
        db.update_mission_plan(mission_id, plan)  # l'auto-réparation est conservée pour les prochaines exécutions
    db.finish_run(run_id, status, summary)
    return run_id
