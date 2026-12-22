"""Non-régression : fausses réussites, exécutions perdues, requêtes d'un autre site."""
import threading
import time
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer

import pytest

from phantom import DEMO_MISSION, db, orchestrator, report, sandbox, web
from phantom.mission import MissionParseError, parse_mission


def test_empty_expectation_is_refused():
    with pytest.raises(MissionParseError, match="attendu vide"):
        parse_mission("Ouvrir /devis.html, vérifier que la page affiche « »")


def test_internal_error_does_not_leave_the_run_unfinished(monkeypatch):
    mid = orchestrator.create_mission(DEMO_MISSION)

    def boom(*a, **k):
        raise OSError("disque plein")

    monkeypatch.setattr(sandbox, "run_tests", boom)
    with pytest.raises(OSError):
        orchestrator.run_mission(mid)
    (run,) = db.list_runs()
    assert run["status"] == "error" and run["finished_at"]
    assert "disque plein" in db.get_run(run["id"])["errors"][0]["message"]


def test_interrupted_runs_are_visible_in_statistics():
    db.create_run(orchestrator.create_mission(DEMO_MISSION), "v1", False, 3)
    assert db.stats()["unfinished"] == 1
    assert "interrompues, hors du taux) : 1" in report.stats_text()


def test_truncated_report_counts_no_success(tmp_path):
    f = tmp_path / "junit.xml"
    f.write_text('<testsuites><testsuite><testcase name="a"/>', encoding="utf-8")
    assert sandbox.parse_junit(f) == []


def test_timeout_also_stops_child_processes(tmp_path):
    """Un petit-fils (Chromium en vrai) qui garde la sortie ouverte ne doit ni bloquer le délai ni survivre."""
    beat = tmp_path / "beat.txt"
    child = f"import time\nwhile True:\n    open({str(beat)!r}, 'a').write('x'); time.sleep(0.1)"
    (tmp_path / "test_mission.py").write_text(
        f"import subprocess, sys\ndef test_x():\n    subprocess.Popen([sys.executable, '-c', {child!r}]).wait()\n",
        encoding="utf-8")
    start = time.monotonic()
    r = sandbox.run_tests(tmp_path, "http://127.0.0.1:1/", False, timeout=8)
    assert r.timed_out and not r.executed and time.monotonic() - start < 25
    assert beat.exists()
    time.sleep(1)
    size = beat.stat().st_size
    time.sleep(1)
    assert beat.stat().st_size == size


@pytest.mark.parametrize("headers", [{"Origin": "https://evil.example"}, {"Host": "evil.example"}])
def test_requests_from_another_site_are_refused(headers):
    srv = ThreadingHTTPServer(("127.0.0.1", 0), web.Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        req = urllib.request.Request(f"http://127.0.0.1:{srv.server_address[1]}/missions",
                                     data=b"mission=x&approve=1", headers=headers)
        with pytest.raises(urllib.error.HTTPError) as ex:
            urllib.request.urlopen(req)
        assert ex.value.code == 403 and db.list_missions() == []
    finally:
        srv.shutdown()
