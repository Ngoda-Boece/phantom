"""Exécution d'un plan dans Chromium via Playwright.

Ce module tourne DANS le bac à sable (sous-processus pytest lancé par
sandbox.py). Garde-fous appliqués ici, au plus près du navigateur :
- toute requête réseau hors 127.0.0.1/localhost est bloquée ;
- avant chaque clic, le texte réel de l'élément est contrôlé : une action
  destructive non approuvée lève BlockedAction au lieu d'être exécutée ;
- chaque échec produit un instantané HTML + capture, utilisés par repair.py.
Le journal des étapes est écrit dans steps.json.
"""
import json
import re
from pathlib import Path
from urllib.parse import urljoin, urlparse

from playwright.sync_api import Error as PWError
from playwright.sync_api import TimeoutError as PWTimeout
from playwright.sync_api import expect, sync_playwright

from .resolver import resolve
from .safety import destructive_reason

STEP_TIMEOUT_MS = 4000
EXPECT_TIMEOUT_MS = 3000
LOCAL_HOSTS = {"127.0.0.1", "localhost"}

_DESCRIBE_JS = """e => [e.innerText, e.value, e.getAttribute('aria-label'), e.id, e.name,
    e.labels ? Array.from(e.labels).map(l => l.innerText).join(' ') : '']
    .filter(Boolean).join(' ')"""


class StepError(AssertionError):
    """Échec d'une étape. Hérite d'AssertionError pour être un « failed » pytest."""

    def __init__(self, index: int, kind: str, message: str):
        super().__init__(f"Étape {index + 1} [{kind}] : {message}")
        self.index, self.kind, self.detail = index, kind, message


class BlockedAction(StepError):
    pass


def is_local(url: str) -> bool:
    p = urlparse(url)
    return p.scheme in ("http", "https") and p.hostname in LOCAL_HOSTS


class Session:
    def __init__(self, plan: dict, base_url: str, workdir, approved: bool = False):
        self.plan = plan
        self.base_url = base_url if base_url.endswith("/") else base_url + "/"
        self.workdir = Path(workdir)
        self.approved = approved
        self.automation_ok: bool | None = None
        self.blocked_requests: list[str] = []
        self.log = [
            {"index": i, "action": s["action"], "target": s.get("target") or s.get("url"),
             "selector": s.get("selector"), "status": "not_run"}
            for i, s in enumerate(plan["steps"])
        ]
        self._pw = self._browser = self._context = self.page = None

    # -- cycle de vie -------------------------------------------------------
    def start(self):
        self._pw = sync_playwright().start()
        self._browser = self._pw.chromium.launch(headless=True)
        self._context = self._browser.new_context(accept_downloads=False)
        self._context.route("**/*", self._route)
        self.page = self._context.new_page()
        self.page.set_default_timeout(STEP_TIMEOUT_MS)

    def close(self):
        try:
            if self.page:
                self.page.screenshot(path=str(self.workdir / "final.png"))
        except PWError:
            pass
        self._write_log()
        for obj in (self._context, self._browser):
            try:
                obj and obj.close()
            except PWError:
                pass
        if self._pw:
            self._pw.stop()

    def _route(self, route):
        url = route.request.url
        if url.startswith(("data:", "blob:")) or is_local(url):
            route.continue_()
        else:
            self.blocked_requests.append(url)
            route.abort("blockedbyclient")

    # -- automatisation -----------------------------------------------------
    def run_steps(self):
        current = 0
        try:
            for current, step in enumerate(self.plan["steps"]):
                self.log[current]["status"] = "running"
                self._run(current, step)
                self.log[current]["status"] = "ok"
            self.automation_ok = True
        except StepError as e:
            self._fail(e.index, "blocked" if isinstance(e, BlockedAction) else "failed", e.kind, e.detail)
            raise
        except Exception as e:  # erreur inattendue : on la rapporte telle quelle
            self._fail(current, "failed", "unexpected", f"{type(e).__name__}: {e}")
            raise
        finally:
            self._write_log()

    def _fail(self, index, status, kind, detail):
        self.automation_ok = False
        self.log[index].update(status=status, error_kind=kind, error=detail)
        try:
            (self.workdir / f"failure_step_{index}.html").write_text(self.page.content(), encoding="utf-8")
            self.page.screenshot(path=str(self.workdir / f"failure_step_{index}.png"))
            self.log[index]["snapshot"] = f"failure_step_{index}.html"
        except PWError:
            pass

    def _run(self, i: int, step: dict):
        action = step["action"]
        if action == "goto":
            raw = step["url"]
            url = raw if re.match(r"^https?://", raw, re.I) else urljoin(self.base_url, raw.lstrip("/"))
            if not is_local(url):
                raise BlockedAction(i, "network", f"navigation vers {url} refusée (hors bac à sable)")
            try:
                resp = self.page.goto(url, wait_until="load")
            except PWError as e:
                raise StepError(i, "navigation", str(e).splitlines()[0])
            if resp is None or resp.status >= 400:
                raise StepError(i, "navigation", f"{url} a répondu HTTP {resp.status if resp else '?'}")
            return

        selector = step.get("selector")
        if not selector:  # première exécution : on « enregistre » le sélecteur depuis le DOM réel
            match = resolve(self.page.content(), step["target"], action)
            if not match:
                raise StepError(i, "target_not_found", f"aucun élément ne correspond à « {step['target']} »")
            selector = step["selector"] = match.selector
            self.log[i].update(selector=selector, resolved_live=True, score=round(match.score, 2))

        el = self.page.locator(selector).first
        try:
            el.wait_for(state="visible", timeout=STEP_TIMEOUT_MS)
        except PWTimeout:
            raise StepError(i, "selector_not_found", f"sélecteur {selector} introuvable (cible « {step['target']} »)")

        if action in ("click", "check"):
            desc = f"{el.evaluate(_DESCRIBE_JS)} {step['target']}"
            if (why := destructive_reason(desc)) and not self.approved:
                raise BlockedAction(i, "approval_required",
                                    f"action destructive « {step['target']} » (motif : {why}) non approuvée — non exécutée")
        try:
            if action == "fill":
                el.fill(step["value"])
            elif action == "select":
                try:
                    el.select_option(label=step["value"])
                except PWError:
                    el.select_option(value=step["value"])
            elif action == "check":
                el.check()
            elif action == "click":
                el.click()
                self.page.wait_for_load_state("load")
            else:
                raise StepError(i, "unknown_action", action)
        except PWError as e:
            raise StepError(i, "action_failed", str(e).splitlines()[0])

    def _write_log(self):
        data = {"automation_ok": self.automation_ok, "steps": self.log, "blocked_requests": self.blocked_requests}
        (self.workdir / "steps.json").write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")

    # -- vérifications -------------------------------------------------------
    def require_automation_ok(self):
        if self.automation_ok is not True:
            raise AssertionError("Non vérifiable : l'automatisation n'est pas allée au bout.")

    def check_text(self, expected: str):
        expect(self.page.locator("body")).to_contain_text(expected, timeout=EXPECT_TIMEOUT_MS)

    def check_title(self, expected: str):
        expect(self.page).to_have_title(re.compile(re.escape(expected)), timeout=EXPECT_TIMEOUT_MS)

    def check_url(self, expected: str):
        expect(self.page).to_have_url(re.compile(re.escape(expected)), timeout=EXPECT_TIMEOUT_MS)
