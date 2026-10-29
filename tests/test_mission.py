import pytest

from phantom import DEMO_DESTRUCTIVE_MISSION, DEMO_MISSION
from phantom.mission import MissionParseError, parse_mission


def test_demo_mission_is_fully_parsed():
    plan = parse_mission(DEMO_MISSION)
    assert [s["action"] for s in plan["steps"]] == ["goto", "fill", "fill", "select", "check", "click"]
    assert plan["steps"][1] == {"action": "fill", "target": "Nom", "value": "Alice Martin", "selector": None}
    assert plan["steps"][3]["value"] == "Pro" and plan["steps"][3]["target"] == "Formule"
    assert plan["steps"][4]["target"] == "J'accepte les conditions"
    assert plan["expectations"] == [{"kind": "text", "value": "Merci Alice Martin"},
                                    {"kind": "text", "value": "formule Pro"}]
    assert not plan["requires_approval"] and not plan["warnings"]


def test_quoted_values_keep_commas_and_keywords():
    plan = parse_mission("Ouvrir /a.html, saisir « Dupont, puis Durand » dans Nom, vérifier que la page affiche \"ok, merci\"")
    assert plan["steps"][1]["value"] == "Dupont, puis Durand"
    assert plan["expectations"][0]["value"] == "ok, merci"


def test_unknown_sentence_is_rejected_not_ignored():
    with pytest.raises(MissionParseError) as ex:
        parse_mission("Ouvrir /a.html, danser la salsa, cliquer sur OK")
    assert any("danser la salsa" in p for p in ex.value.problems)


def test_mission_must_start_with_a_page():
    with pytest.raises(MissionParseError):
        parse_mission("cliquer sur OK")


def test_destructive_action_requires_approval():
    plan = parse_mission(DEMO_DESTRUCTIVE_MISSION)
    assert plan["requires_approval"]
    assert "Supprimer mon compte" in plan["approval_reasons"][0]


def test_warnings_for_missing_expectations_and_external_url():
    plan = parse_mission("Ouvrir https://example.com/, cliquer sur OK")
    assert any("externe" in w for w in plan["warnings"])
    assert any("Aucun résultat attendu" in w for w in plan["warnings"])
