"""Interface locale (bibliothèque standard uniquement) : http://127.0.0.1:8765"""
import html
import mimetypes
import re
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from . import DEMO_DESTRUCTIVE_MISSION, DEMO_MISSION, db, demo_server, orchestrator
from .mission import MissionParseError
from .report import LIMITS, STATUS_LABELS

_run_lock = threading.Lock()  # une exécution à la fois
e = html.escape

CSS = """
:root { --bg:#f6f7f9; --card:#fff; --fg:#1d2330; --muted:#667085; --line:#e4e7ec;
        --ok:#067647; --ko:#b42318; --warn:#b54708; --accent:#2b59c3; }
body { font-family: system-ui, sans-serif; background: var(--bg); color: var(--fg); margin: 0; }
header { background:#101828; color:#fff; padding:14px 24px; display:flex; gap:24px; align-items:baseline; }
header a { color:#fff; text-decoration:none; font-weight:700; letter-spacing:.08em; }
header span { color:#98a2b3; font-size:14px; }
main { max-width: 1040px; margin: 24px auto; padding: 0 16px; }
.card { background: var(--card); border:1px solid var(--line); border-radius:10px; padding:18px 20px; margin-bottom:18px; }
h1 { font-size: 22px; margin: 0 0 12px; } h2 { font-size: 17px; margin: 0 0 12px; }
table { width:100%; border-collapse: collapse; font-size: 14px; }
th, td { text-align:left; padding:7px 8px; border-bottom:1px solid var(--line); vertical-align: top; }
th { color: var(--muted); font-weight:600; }
textarea { width:100%; min-height:110px; font: 14px/1.4 ui-monospace, monospace; box-sizing:border-box; padding:8px; }
button { background: var(--accent); color:#fff; border:0; border-radius:6px; padding:9px 16px; cursor:pointer; font-size:14px; }
.row { display:flex; gap:16px; flex-wrap:wrap; align-items:center; margin-top:10px; font-size:14px; }
.badge { display:inline-block; padding:2px 8px; border-radius:99px; font-size:12px; font-weight:700; color:#fff; }
.success { background: var(--ok); } .failed, .error { background: var(--ko); }
.blocked, .unverified, .running { background: var(--warn); }
.passed { color: var(--ok); font-weight:700; } .failed-t, .error-t { color: var(--ko); font-weight:700; }
.kpis { display:flex; gap:16px; flex-wrap:wrap; } .kpi { flex:1; min-width:160px; }
.kpi b { display:block; font-size: 28px; } .kpi span { color: var(--muted); font-size: 13px; }
.muted { color: var(--muted); font-size: 13px; } code { font-size: 12.5px; word-break: break-all; }
.err { color: var(--ko); } ul { margin: 6px 0; padding-left: 20px; }
pre { background:#f2f4f7; padding:10px; overflow:auto; font-size:12.5px; }
"""


def page(title: str, body: str) -> bytes:
    return f"""<!doctype html><html lang="fr"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>{e(title)} — PHANTOM</title>
<style>{CSS}</style></head><body>
<header><a href="/">PHANTOM</a><span>automatisations testées, auto-réparées, qui signalent leurs échecs</span></header>
<main>{body}</main></body></html>""".encode("utf-8")


def badge(status: str) -> str:
    return f'<span class="badge {e(status)}">{e(STATUS_LABELS.get(status, status))}</span>'


def run_form(action: str, default_site: str = "v1") -> str:
    opts = "".join(f'<option value="{k}"{" selected" if k == default_site else ""}>{k} — {e(v)}</option>'
                   for k, v in demo_server.SITE_VERSIONS.items())
    return f"""<div class="row"><label>Site : <select name="site">{opts}</select></label>
<label>Tentatives max : <input name="max_attempts" type="number" min="1" max="{orchestrator.MAX_ATTEMPTS_LIMIT}" value="3" style="width:50px"></label>
<label><input type="checkbox" name="approve" value="1"> J'approuve les actions destructives (site de démo)</label>
<button formaction="{action}">Exécuter</button></div>
<p class="muted">L'exécution prend quelques secondes à une minute (navigateur réel + tests pytest).</p>"""


def home_page(error: str = "", text: str = DEMO_MISSION) -> bytes:
    s = db.stats()
    rate = "—" if s["success_rate"] is None else f"{s['success_rate']:.0%}"
    missions = "".join(
        f'<tr><td><a href="/missions/{m["id"]}">#{m["id"]}</a></td><td>{e(m["text"][:140])}</td>'
        f'<td>{badge(m["last_status"]) if m["last_status"] else "—"}</td><td>{m["runs"]}</td><td>v{m["plan_version"]}</td></tr>'
        for m in db.list_missions())
    runs = "".join(
        f'<tr><td><a href="/runs/{r["id"]}">#{r["id"]}</a></td><td><a href="/missions/{r["mission_id"]}">#{r["mission_id"]}</a></td>'
        f'<td>{e(r["site_version"])}</td><td>{badge(r["status"])}</td><td>{r["n_attempts"]}</td><td>{e(r["summary"] or "")}</td></tr>'
        for r in db.list_runs(15))
    unresolved = "".join(
        f'<tr><td><a href="/runs/{u["run_id"]}">#{u["run_id"]}</a></td><td>#{u["mission_id"]} ({e(u["site_version"])})</td>'
        f'<td><code>{e(u["kind"])}</code></td><td>{e(u["message"].splitlines()[0][:220])}</td></tr>'
        for u in s["unresolved"])
    err = f'<p class="err"><b>Mission refusée :</b></p><ul class="err">{error}</ul>' if error else ""
    return page("Tableau de bord", f"""
<div class="card kpis">
  <div class="kpi"><b>{rate}</b><span>taux de réussite ({s['total_runs']} exécutions{f", {s['unfinished']} sans fin enregistrée" if s['unfinished'] else ""})</span></div>
  <div class="kpi"><b>{s['by_status'].get('success', 0)}</b><span>réussies</span></div>
  <div class="kpi"><b>{s['by_status'].get('failed', 0) + s['by_status'].get('error', 0)}</b><span>échouées</span></div>
  <div class="kpi"><b>{s['by_status'].get('blocked', 0)}</b><span>bloquées (approbation)</span></div>
  <div class="kpi"><b>{len(s['unresolved'])}</b><span>erreurs non résolues</span></div>
</div>
<div class="card"><h2>Nouvelle mission</h2>{err}
<form method="post"><textarea name="mission">{e(text)}</textarea>
<p class="muted">Phrases comprises : ouvrir /page.html · remplir X avec « v » · saisir « v » dans X · choisir « v » dans X ·
cocher X · cliquer sur X · vérifier que la page affiche « texte » · vérifier que le titre contient « t » · vérifier que l'URL contient « u ».
Exemple d'action destructive : <code>{e(DEMO_DESTRUCTIVE_MISSION)}</code></p>
{run_form("/missions")}</form></div>
<div class="card"><h2>Erreurs non résolues</h2><table><tr><th>Exéc.</th><th>Mission</th><th>Type</th><th>Message</th></tr>
{unresolved or '<tr><td colspan="4" class="muted">Aucune.</td></tr>'}</table></div>
<div class="card"><h2>Missions</h2><table><tr><th>#</th><th>Mission</th><th>Dernier statut</th><th>Exéc.</th><th>Plan</th></tr>
{missions or '<tr><td colspan="5" class="muted">Aucune mission.</td></tr>'}</table></div>
<div class="card"><h2>Dernières exécutions</h2><table><tr><th>#</th><th>Mission</th><th>Site</th><th>Statut</th><th>Tentatives</th><th>Résumé</th></tr>
{runs or '<tr><td colspan="6" class="muted">Aucune exécution.</td></tr>'}</table></div>""")


def plan_table(plan: dict) -> str:
    rows = "".join(
        f'<tr><td>{i}</td><td>{e(s["action"])}</td><td>{e(s.get("target") or s.get("url", ""))}</td>'
        f'<td>{e(s.get("value", ""))}</td><td><code>{e(s.get("selector") or "à enregistrer")}</code></td></tr>'
        for i, s in enumerate(plan["steps"], 1))
    exps = "".join(f"<li>{e(x['kind'])} : « {e(x['value'])} »</li>" for x in plan["expectations"])
    warn = "".join(f"<li>{e(w)}</li>" for w in plan["warnings"] + [f"Approbation requise : {r}" for r in plan["approval_reasons"]])
    return (f'<table><tr><th>#</th><th>Action</th><th>Cible</th><th>Valeur</th><th>Sélecteur</th></tr>{rows}</table>'
            f'<p><b>Résultats attendus</b></p><ul>{exps or "<li>aucun</li>"}</ul>'
            + (f'<p><b>Avertissements</b></p><ul class="err">{warn}</ul>' if warn else ""))


def mission_page(mid: int) -> bytes | None:
    m = db.get_mission(mid)
    if not m:
        return None
    runs = "".join(f'<tr><td><a href="/runs/{r["id"]}">#{r["id"]}</a></td><td>{e(r["site_version"])}</td><td>{badge(r["status"])}</td>'
                   f'<td>{r["n_attempts"]}</td><td>{e(r["summary"] or "")}</td></tr>' for r in db.list_runs(50, mid))
    return page(f"Mission {mid}", f"""
<div class="card"><h1>Mission #{mid} <span class="muted">plan v{m['plan_version']}</span></h1><p>{e(m['text'])}</p>
<form method="post">{run_form(f"/missions/{mid}/run", "v2")}</form></div>
<div class="card"><h2>Plan actuel</h2>{plan_table(m['plan'])}</div>
<div class="card"><h2>Exécutions</h2><table><tr><th>#</th><th>Site</th><th>Statut</th><th>Tentatives</th><th>Résumé</th></tr>{runs}</table></div>""")


NO_TESTS_ROW = '<tr><td colspan="3" class="err">Aucun résultat de test : rien n\'est déclaré réussi.</td></tr>'


def test_row(t: dict) -> str:
    cls = "passed" if t["outcome"] == "passed" else f"{t['outcome']}-t"
    msg = f"<pre>{e(t['message'])}</pre>" if t["message"] else ""
    return f'<tr><td><code>{e(t["name"])}</code></td><td class="{cls}">{e(t["outcome"])}</td><td>{msg}</td></tr>'


def run_page(rid: int) -> bytes | None:
    run = db.get_run(rid)
    if not run:
        return None
    final_id = run["attempts"][-1]["id"] if run["attempts"] else None
    unresolved = [x for x in run["errors"] if not x["resolved"] and x["attempt_id"] in (None, final_id)]
    attempts = []
    for a in run["attempts"]:
        rel = Path(a["workdir"]).relative_to(db.home() / "runs").as_posix()
        repair = ""
        if a["repair"]:
            repair = "<p><b>Corrections appliquées avant cette tentative</b></p><table><tr><th>Étape</th><th>Cible</th><th>Avant</th><th>Après</th><th>Confiance</th><th>Raison</th></tr>" + "".join(
                f'<tr><td>{c["step"]}</td><td>{e(c["target"])}</td><td><code>{e(str(c["old"]))}</code></td><td><code>{e(c["new"])}</code></td>'
                f'<td>{c["score"]}</td><td>{e(c["why"])}</td></tr>' for c in a["repair"]["changes"]) + "</table>"
        tests = "".join(test_row(t) for t in a["tests"])
        steps = ""
        if a["steps"]:
            steps = "<details><summary>Journal des étapes</summary><table><tr><th>#</th><th>Action</th><th>Cible</th><th>Sélecteur</th><th>Statut</th><th>Erreur</th></tr>" + "".join(
                f'<tr><td>{s["index"] + 1}</td><td>{e(s["action"])}</td><td>{e(str(s["target"]))}</td><td><code>{e(str(s.get("selector") or ""))}</code></td>'
                f'<td>{e(s["status"])}</td><td>{e(s.get("error", ""))}</td></tr>' for s in a["steps"]["steps"]) + "</table></details>"
        files = " · ".join(f'<a href="/files/{rel}/{f}">{f}</a>' for f in ("test_mission.py", "plan.json", "junit.xml", "final.png", "pytest_output.txt")
                           if (Path(a["workdir"]) / f).exists())
        attempts.append(f"""<div class="card"><h2>Tentative {a['n']} — {a['passed']} réussi(s), {a['failed']} échoué(s)
<span class="muted">{'exécutée' if a['executed'] else 'NON exécutée'} · {a['duration']} s</span></h2>{repair}
<table><tr><th>Test</th><th>Résultat</th><th>Message</th></tr>{tests or NO_TESTS_ROW}</table>
{steps}<p class="muted">Fichiers : {files}</p></div>""")
    errs = "".join(f'<li><code>{e(x["kind"])}</code> {e(x["message"].splitlines()[0][:300])}</li>' for x in unresolved)
    return page(f"Exécution {rid}", f"""
<div class="card"><h1>Exécution #{rid} {badge(run['status'])}</h1>
<p>Mission <a href="/missions/{run['mission_id']}">#{run['mission_id']}</a> · site <b>{e(run['site_version'])}</b> ·
approbation : {'oui' if run['approved'] else 'non'} · {len(run['attempts'])}/{run['max_attempts']} tentative(s)</p>
<p><b>{e(run['summary'] or '')}</b></p>
<p><b>Erreurs non résolues</b></p><ul class="err">{errs or '<li class="muted">aucune</li>'}</ul></div>
{''.join(attempts)}
<div class="card"><h2>Limites de ce résultat</h2><ul>{''.join(f'<li>{e(x)}</li>' for x in LIMITS)}</ul></div>""")


class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        pass

    def _send(self, body: bytes, status=200, ctype="text/html; charset=utf-8"):
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _redirect(self, to: str):
        self.send_response(303)
        self.send_header("Location", to)
        self.end_headers()

    def _not_found(self):
        self._send(page("Introuvable", "<div class='card'>Page introuvable.</div>"), 404)

    def _local_request(self) -> bool:
        """Refuse les requêtes venues d'un autre site ouvert dans le navigateur (CSRF, DNS rebinding) :
        elles pourraient lancer une mission en cochant elles-mêmes l'approbation."""
        host = self.headers.get("Host", "")
        origin = self.headers.get("Origin")
        return urlparse(f"//{host}").hostname in ("127.0.0.1", "localhost") and origin in (None, f"http://{host}")

    def do_GET(self):
        if not self._local_request():
            return self._send(page("Refusé", "<div class='card'>Requête refusée.</div>"), 403)
        path = urlparse(self.path).path
        if path == "/":
            return self._send(home_page())
        if m := re.fullmatch(r"/missions/(\d+)", path):
            return self._send(body) if (body := mission_page(int(m.group(1)))) else self._not_found()
        if m := re.fullmatch(r"/runs/(\d+)", path):
            return self._send(body) if (body := run_page(int(m.group(1)))) else self._not_found()
        if m := re.fullmatch(r"/files/(run_\d+/attempt_\d+)/([\w.]+)", path):
            root = (db.home() / "runs").resolve()
            f = (root / m.group(1) / m.group(2)).resolve()
            if f.is_file() and root in f.parents:
                ctype = mimetypes.guess_type(f.name)[0] or "text/plain"
                if ctype.startswith("text/") or f.suffix in (".py", ".json", ".xml"):
                    ctype = "text/plain; charset=utf-8"
                return self._send(f.read_bytes(), ctype=ctype)
        return self._not_found()

    def do_POST(self):
        path = urlparse(self.path).path
        length = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(length)
        if not self._local_request():
            return self._send(page("Refusé", "<div class='card'>Requête refusée.</div>"), 403)
        form = {k: v[0] for k, v in parse_qs(raw.decode("utf-8", errors="replace")).items()}
        site = form.get("site", "v1")
        approve = form.get("approve") == "1"
        attempts = int(form["max_attempts"]) if form.get("max_attempts", "").isdecimal() else 3
        if path == "/missions":
            try:
                mid = orchestrator.create_mission(form.get("mission", ""))
            except MissionParseError as ex:
                return self._send(home_page("".join(f"<li>{e(p)}</li>" for p in ex.problems), form.get("mission", "")), 400)
        elif m := re.fullmatch(r"/missions/(\d+)/run", path):
            mid = int(m.group(1))
            if not db.get_mission(mid):
                return self._not_found()
        else:
            return self._not_found()
        with _run_lock:
            rid = orchestrator.run_mission(mid, site, approve, attempts)
        self._redirect(f"/runs/{rid}")


def serve(port: int = 8765):
    srv = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    print(f"PHANTOM : http://127.0.0.1:{port}  (Ctrl+C pour arrêter) — données : {db.home()}")
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
