"""Serveur HTTP local (127.0.0.1, port libre) pour le site de démonstration."""
import functools
import threading
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

DEMO_ROOT = Path(__file__).resolve().parent.parent / "demo_site"
SITE_VERSIONS = {
    "v1": "Version d'origine (enregistrement de la mission)",
    "v2": "Refonte : identifiants HTML renommés, libellé du bouton modifié",
    "v3": "Régression du site : le message de confirmation est faux",
}

_server: ThreadingHTTPServer | None = None
_lock = threading.Lock()


class _QuietHandler(SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass


def base_url() -> str:
    """Démarre le serveur au premier appel et retourne son URL racine."""
    global _server
    with _lock:
        if _server is None:
            handler = functools.partial(_QuietHandler, directory=str(DEMO_ROOT))
            _server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
            threading.Thread(target=_server.serve_forever, daemon=True).start()
        return f"http://127.0.0.1:{_server.server_address[1]}/"
