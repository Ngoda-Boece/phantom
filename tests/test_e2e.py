"""Tests de bout en bout : vrai Chromium, vrais sous-processus pytest, vraie base SQLite."""
import threading
import urllib.parse
import urllib.request
from http.server import ThreadingHTTPServer

import pytest

from phantom import DEMO_DESTRUCTIVE_MISSION, DEMO_MISSION, db, orchestrator, web

pytestmark = pytest.mark.e2e


def test_record_repair_and_regression_scenario(isolated_home):
    mid = orchestrator.create_mission(DEMO_MISSION)

    r1 = db.get_run(orchestrator.run_mission(mid, "v1"))
    assert r1["status"] == "success" and len(r1["attempts"]) == 1
    assert all(t["outcome"] == "passed" for t in r1["attempts"][0]["tests"])
    assert db.get_mission(mid)["plan"]["steps"][1]["selector"] == "#nom"  # sélecteurs enregistrés

    r2 = db.get_run(orchestrator.run_mission(mid, "v2"))
    assert r2["status"] == "success" and len(r2["attempts"]) == 2
    assert r2["attempts"][0]["passed"] == 0
    assert {c["new"] for c in r2["attempts"][1]["repair"]["changes"]} >= {"#customer-name", "#submit-btn"}
    assert all(e["resolved"] for e in r2["errors"])
    assert db.get_mission(mid)["plan_version"] == 3  # enregistrement puis réparation conservés

    r3 = db.get_run(orchestrator.run_mission(mid, "v3"))
    assert r3["status"] == "failed"
    final = r3["attempts"][-1]
    assert final["executed"] and final["passed"] == 1 and final["failed"] == 2
    kinds = {e["kind"] for e in r3["errors"] if not e["resolved"]}
    assert {"test_failed", "unrepairable"} <= kinds
    assert db.get_mission(mid)["plan"]["expectations"][0]["value"] == "Merci Alice Martin"  # attendus intacts

    s = db.stats()
    assert s["total_runs"] == 3 and s["success_rate"] == pytest.approx(2 / 3)
    assert len(s["unresolved"]) == 3


def test_destructive_mission_blocked_without_approval(isolated_home):
    mid = orchestrator.create_mission(DEMO_DESTRUCTIVE_MISSION)
    run = db.get_run(orchestrator.run_mission(mid, "v1"))
    assert run["status"] == "blocked" and run["attempts"] == []
    assert not (isolated_home / "runs").exists()  # rien n'a été exécuté

    run = db.get_run(orchestrator.run_mission(mid, "v1", approved=True))
    assert run["status"] == "success"


def test_runtime_guard_blocks_destructive_click_hidden_behind_harmless_label(isolated_home):
    mid = orchestrator.create_mission("Ouvrir /devis.html, cliquer sur « Valider », vérifier que la page affiche « supprimé »")
    plan = db.get_mission(mid)["plan"]
    assert not plan["requires_approval"]
    plan["steps"][1]["selector"] = "#supprimer"  # simule une mauvaise réparation
    db.update_mission_plan(mid, plan)
    run = db.get_run(orchestrator.run_mission(mid, "v1"))
    assert run["status"] == "blocked"
    step = run["attempts"][0]["steps"]["steps"][1]
    assert step["status"] == "blocked" and step["error_kind"] == "approval_required"
    assert run["attempts"][0]["passed"] == 0


def test_external_navigation_is_blocked(isolated_home):
    mid = orchestrator.create_mission("Ouvrir https://example.com/, vérifier que la page affiche « Example »")
    run = db.get_run(orchestrator.run_mission(mid, "v1"))
    assert run["status"] == "blocked"
    assert run["attempts"][0]["steps"]["steps"][0]["error_kind"] == "network"


def test_web_ui_creates_and_runs_mission(isolated_home):
    srv = ThreadingHTTPServer(("127.0.0.1", 0), web.Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{srv.server_address[1]}"
    try:
        assert "Nouvelle mission" in urllib.request.urlopen(base + "/").read().decode()
        data = urllib.parse.urlencode({"mission": DEMO_MISSION, "site": "v1", "max_attempts": "2"}).encode()
        resp = urllib.request.urlopen(base + "/missions", data=data)  # suit la redirection 303
        html = resp.read().decode()
        assert resp.url.startswith(base + "/runs/") and "RÉUSSIE" in html
        assert "test_mission.py" in html
        code = urllib.request.urlopen(base + "/files/run_0001/attempt_1/test_mission.py").read().decode()
        assert "check_text('Merci Alice Martin')" in code
        with pytest.raises(urllib.error.HTTPError):
            urllib.request.urlopen(base + "/files/run_0001/attempt_1/..%2F..%2Fphantom.db")
        bad = urllib.parse.urlencode({"mission": "faire le café"}).encode()
        with pytest.raises(urllib.error.HTTPError) as ex:
            urllib.request.urlopen(base + "/missions", data=bad)
        assert ex.value.code == 400
    finally:
        srv.shutdown()
