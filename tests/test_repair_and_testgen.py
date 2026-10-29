import ast

from phantom import DEMO_MISSION
from phantom.mission import parse_mission
from phantom.repair import propose
from phantom.testgen import generate

V1_SELECTORS = ["#nom", "#email", "#formule", "#cgu", "#envoyer"]


def recorded_plan():
    plan = parse_mission(DEMO_MISSION)
    for step, sel in zip(plan["steps"][1:], V1_SELECTORS):
        step["selector"] = sel
    return plan


def failure_log(index, kind, snapshot="snap.html"):
    return {"automation_ok": False, "steps": [
        {"index": i, "status": "ok"} for i in range(index)] + [
        {"index": index, "status": "failed", "error_kind": kind, "error": "x", "snapshot": snapshot}]}


def test_repair_fixes_all_stale_selectors_on_same_page(tmp_path, demo_html):
    (tmp_path / "snap.html").write_text(demo_html("v2"), encoding="utf-8")
    plan = recorded_plan()
    prop = propose(plan, failure_log(1, "selector_not_found"), tmp_path)
    assert prop.ok
    assert [s.get("selector") for s in prop.plan["steps"][1:]] == \
        ["#customer-name", "#customer-email", "#plan-select", "#terms-ok", "#submit-btn"]
    # le plan d'origine n'est pas modifié, les valeurs et attendus non plus
    assert plan["steps"][1]["selector"] == "#nom"
    assert prop.plan["expectations"] == plan["expectations"]
    assert [s.get("value") for s in prop.plan["steps"]] == [s.get("value") for s in plan["steps"]]


def test_expectation_failure_is_never_repaired(tmp_path):
    log = {"automation_ok": True, "steps": [{"index": i, "status": "ok"} for i in range(6)]}
    prop = propose(recorded_plan(), log, tmp_path)
    assert not prop.ok and "jamais les résultats attendus" in prop.reason


def test_blocked_and_non_repairable_failures(tmp_path):
    blocked = {"steps": [{"index": 0, "status": "blocked", "error": "approbation"}]}
    assert not propose(recorded_plan(), blocked, tmp_path).ok
    assert not propose(recorded_plan(), failure_log(0, "navigation"), tmp_path).ok
    assert not propose(recorded_plan(), None, tmp_path).ok


def test_missing_target_in_snapshot_is_reported(tmp_path):
    (tmp_path / "snap.html").write_text("<html><body><p>Maintenance</p></body></html>", encoding="utf-8")
    prop = propose(recorded_plan(), failure_log(1, "selector_not_found"), tmp_path)
    assert not prop.ok and "introuvable" in prop.reason


def test_generated_tests_are_valid_and_explicit():
    code = generate(recorded_plan())
    tree = ast.parse(code)
    names = [n.name for n in tree.body if isinstance(n, ast.FunctionDef)]
    assert names == ["session", "test_00_automatisation", "test_01_attendu_text", "test_02_attendu_text"]
    assert "session.check_text('Merci Alice Martin')" in code


def test_generated_tests_cannot_be_injected():
    payload = "x'); import os; os.system('calc') #"
    plan = parse_mission(f"Ouvrir /a.html\nvérifier que la page affiche « {payload} »")
    tree = ast.parse(generate(plan))
    calls = [n for n in ast.walk(tree) if isinstance(n, ast.Call) and getattr(n.func, "attr", "") == "check_text"]
    assert len(calls) == 1 and calls[0].args[0].value == payload
    assert not any(isinstance(n, ast.Call) and getattr(n.func, "attr", "") == "system" for n in ast.walk(tree))
