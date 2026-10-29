from pathlib import Path

import pytest

DEMO = Path(__file__).resolve().parent.parent / "demo_site"


@pytest.fixture(autouse=True)
def isolated_home(tmp_path, monkeypatch):
    """Chaque test utilise sa propre base SQLite et ses propres dossiers d'exécution."""
    monkeypatch.setenv("PHANTOM_HOME", str(tmp_path / "home"))
    return tmp_path / "home"


@pytest.fixture
def demo_html():
    return lambda version: (DEMO / version / "devis.html").read_text(encoding="utf-8")
