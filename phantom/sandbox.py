"""Exécution isolée des tests générés.

Isolation V1 (niveau processus, pas conteneur) :
- sous-processus pytest séparé, répertoire de travail dédié par tentative ;
- environnement réduit au strict nécessaire (pas de clés API ni variables du shell) ;
- délai maximal, puis arrêt forcé ;
- réseau du navigateur limité à localhost (voir executor.py).

Seul le rapport junit.xml produit par pytest fait foi : si le fichier est
absent ou vide, aucun test n'est compté comme réussi.
"""
import os
import subprocess
import sys
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
_ENV_KEEP = ["PATH", "SYSTEMROOT", "WINDIR", "COMSPEC", "PATHEXT", "TEMP", "TMP",
             "LOCALAPPDATA", "APPDATA", "USERPROFILE", "HOME", "PLAYWRIGHT_BROWSERS_PATH"]


@dataclass
class TestCase:
    name: str
    outcome: str  # passed | failed | error | skipped
    message: str = ""


@dataclass
class SandboxResult:
    executed: bool
    exit_code: int | None
    duration: float
    tests: list[TestCase] = field(default_factory=list)
    output_tail: str = ""
    timed_out: bool = False

    @property
    def passed(self) -> int:
        return sum(t.outcome == "passed" for t in self.tests)

    @property
    def failed(self) -> int:
        return sum(t.outcome in ("failed", "error") for t in self.tests)

    @property
    def all_passed(self) -> bool:
        return self.executed and self.exit_code == 0 and bool(self.tests) and self.failed == 0 \
            and all(t.outcome == "passed" for t in self.tests)


def parse_junit(path: Path) -> list[TestCase]:
    if not path.exists():
        return []
    tests = []
    for tc in ET.parse(path).getroot().iter("testcase"):
        outcome, message = "passed", ""
        for child, name in (("failure", "failed"), ("error", "error"), ("skipped", "skipped")):
            node = tc.find(child)
            if node is not None:
                outcome = name
                message = (node.get("message") or node.text or "").strip()[:800]
                break
        tests.append(TestCase(tc.get("name", "?"), outcome, message))
    return tests


def run_tests(workdir: Path, base_url: str, approved: bool, timeout: int = 120) -> SandboxResult:
    import time
    workdir = Path(workdir)
    (workdir / "pytest.ini").write_text("[pytest]\n", encoding="utf-8")  # rootdir = workdir
    junit = workdir / "junit.xml"
    env = {k: os.environ[k] for k in _ENV_KEEP if k in os.environ}
    env.update(PYTHONPATH=str(PROJECT_ROOT), PYTHONIOENCODING="utf-8", PYTHONDONTWRITEBYTECODE="1",
               PHANTOM_BASE_URL=base_url, PHANTOM_APPROVED="1" if approved else "0")
    cmd = [sys.executable, "-m", "pytest", "test_mission.py", "-q", "-p", "no:cacheprovider",
           f"--junitxml={junit.name}", "-o", "junit_family=xunit1"]
    start = time.monotonic()
    try:
        proc = subprocess.run(cmd, cwd=workdir, env=env, capture_output=True, text=True,
                              encoding="utf-8", errors="replace", timeout=timeout)
    except subprocess.TimeoutExpired as e:
        out = (e.stdout or "") if isinstance(e.stdout, str) else ""
        return SandboxResult(False, None, time.monotonic() - start, parse_junit(junit), out[-3000:], timed_out=True)
    duration = time.monotonic() - start
    (workdir / "pytest_output.txt").write_text(proc.stdout + proc.stderr, encoding="utf-8")
    tests = parse_junit(junit)
    return SandboxResult(bool(tests), proc.returncode, duration, tests, (proc.stdout + proc.stderr)[-3000:])
