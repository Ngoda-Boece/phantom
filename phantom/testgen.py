"""Génère le fichier pytest d'une tentative à partir du plan.

Le fichier généré ne contient que des données (littéraux produits par repr)
et des appels à l'exécuteur validé : aucun code issu de la mission n'est
exécuté tel quel. Chaque résultat attendu devient un test distinct, avec sa
valeur attendue écrite en clair.
"""
import re

HEADER = '''# Généré par PHANTOM — ne pas modifier à la main.
# Mission : {mission}
import json
import os
import pathlib

import pytest

from phantom.executor import Session

HERE = pathlib.Path(__file__).parent
PLAN = json.loads((HERE / "plan.json").read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def session():
    s = Session(PLAN, base_url=os.environ["PHANTOM_BASE_URL"], workdir=HERE,
                approved=os.environ.get("PHANTOM_APPROVED") == "1")
    s.start()
    yield s
    s.close()


def test_00_automatisation(session):
    """Toutes les étapes de la mission s'exécutent sans erreur."""
    session.run_steps()
'''

_CHECKS = {
    "text": ("check_text", "la page contient le texte"),
    "title": ("check_title", "le titre de la page contient"),
    "url": ("check_url", "l'URL contient"),
}


def _comment(s: str) -> str:
    return re.sub(r"[\r\n]+", " ", s)


def test_name(index: int, kind: str) -> str:
    return f"test_{index:02d}_attendu_{kind}"


def generate(plan: dict) -> str:
    parts = [HEADER.format(mission=_comment(plan["mission"])[:200])]
    for i, exp in enumerate(plan["expectations"], start=1):
        method, label = _CHECKS[exp["kind"]]
        parts.append(f'''

def {test_name(i, exp["kind"])}(session):
    # Attendu : {_comment(label)} {_comment(repr(exp["value"]))}
    session.require_automation_ok()
    session.{method}({exp["value"]!r})
''')
    return "".join(parts)
