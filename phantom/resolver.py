"""Trouve, dans un instantané HTML, l'élément correspondant à une cible humaine
(« Email », « Envoyer la demande »...) et produit un sélecteur CSS/Playwright.

Pur Python (html.parser) : testable sans navigateur et utilisable sur les
instantanés enregistrés lors d'un échec.

Formes de sélecteurs produites (et seules comprises par selector_matches) :
    #id    tag[name="x"]    button:has-text("x")    a:has-text("x")
    input[type="submit"][value="x"]
"""
import re
from dataclasses import dataclass, field
from difflib import SequenceMatcher
from html.parser import HTMLParser

from .safety import normalize

MIN_SCORE = 0.6
_TEXT_INPUT_TYPES = {"", "text", "email", "tel", "number", "password", "search", "url", "date"}
_ID_RX = re.compile(r"^[A-Za-z][\w-]*$")


@dataclass
class Element:
    tag: str
    attrs: dict
    text: str = ""
    labels: list = field(default_factory=list)

    @property
    def type(self) -> str:
        return (self.attrs.get("type") or "").lower()

    def names(self) -> list[str]:
        """Tous les textes qui décrivent l'élément pour un humain ou un script."""
        out = list(self.labels)
        for key in ("aria-label", "placeholder", "title", "name", "id"):
            if self.attrs.get(key):
                out.append(self.attrs[key])
        if self.text:
            out.append(self.text)
        if self.tag == "input" and self.type in ("submit", "button") and self.attrs.get("value"):
            out.append(self.attrs["value"])
        return [n for n in out if n and n.strip()]

    def kind_ok(self, action: str) -> bool:
        if self.tag == "input" and self.type == "hidden":
            return False
        if action == "fill":
            return self.tag == "textarea" or (self.tag == "input" and self.type in _TEXT_INPUT_TYPES)
        if action == "select":
            return self.tag == "select"
        if action == "check":
            return self.tag == "input" and self.type in ("checkbox", "radio")
        if action == "click":
            return self.tag in ("button", "a") or self.attrs.get("role") == "button" or \
                (self.tag == "input" and self.type in ("submit", "button", "checkbox", "radio"))
        return False

    def selectors(self) -> list[str]:
        """Sélecteurs candidats, du plus stable au moins stable."""
        out = []
        if _ID_RX.match(self.attrs.get("id") or ""):
            out.append(f"#{self.attrs['id']}")
        if self.attrs.get("name"):
            out.append(f'{self.tag}[name="{_q(self.attrs["name"])}"]')
        if self.tag in ("button", "a") and self.text:
            out.append(f'{self.tag}:has-text("{_q(self.text)}")')
        if self.tag == "input" and self.type == "submit" and self.attrs.get("value"):
            out.append(f'input[type="submit"][value="{_q(self.attrs["value"])}"]')
        return out


def _q(s: str) -> str:
    return s.replace("\\", "\\\\").replace('"', '\\"')


class _DomParser(HTMLParser):
    INTERESTING = {"input", "textarea", "select", "button", "a"}
    VOID = {"input", "br", "img", "hr", "meta", "link"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.elements: list[Element] = []
        self._open: list[Element] = []        # éléments intéressants dont on collecte le texte
        self._labels: list[dict] = []         # labels ouverts : {"for", "text", "children"}
        self._closed_labels: list[dict] = []
        self._skip = 0                        # profondeur dans <script>/<style>/<option>

    def handle_starttag(self, tag, attrs):
        a = {k: (v if v is not None else "") for k, v in attrs}
        if tag in ("script", "style", "option"):
            self._skip += 1
            return
        if tag == "label":
            self._labels.append({"for": a.get("for"), "text": "", "children": []})
            return
        if tag in self.INTERESTING:
            el = Element(tag, a)
            self.elements.append(el)
            for lab in self._labels:
                lab["children"].append(el)
            if tag not in self.VOID:
                self._open.append(el)

    def handle_endtag(self, tag):
        if tag in ("script", "style", "option"):
            self._skip = max(0, self._skip - 1)
            return
        if tag == "label" and self._labels:
            self._closed_labels.append(self._labels.pop())
            return
        for i in range(len(self._open) - 1, -1, -1):
            if self._open[i].tag == tag:
                del self._open[i:]
                break

    def handle_data(self, data):
        if self._skip:
            return
        for el in self._open:
            el.text = _ws(el.text + " " + data)
        for lab in self._labels:
            lab["text"] = _ws(lab["text"] + " " + data)

    def finish(self) -> list[Element]:
        self.close()
        self._closed_labels.extend(self._labels)
        by_id = {e.attrs.get("id"): e for e in self.elements if e.attrs.get("id")}
        for lab in self._closed_labels:
            text = lab["text"].strip()
            if not text:
                continue
            targets = list(lab["children"])
            if lab["for"] and lab["for"] in by_id:
                targets.append(by_id[lab["for"]])
            for el in targets:
                if text not in el.labels:
                    el.labels.append(text)
        return self.elements


def _ws(s: str) -> str:
    return re.sub(r"\s+", " ", s).strip()


def parse_elements(html: str) -> list[Element]:
    p = _DomParser()
    p.feed(html)
    return p.finish()


def similarity(target: str, text: str) -> float:
    a, b = normalize(target), normalize(text)
    if not a or not b:
        return 0.0
    if a == b:
        return 1.0
    ratio = SequenceMatcher(None, a, b).ratio()
    if len(a) >= 3 and (a in b or b in a):
        ratio = max(ratio, 0.85 * min(len(a), len(b)) / max(len(a), len(b)) + 0.15)
    return ratio


@dataclass
class Match:
    selector: str
    score: float
    element: Element


def candidates(html: str, target: str, action: str) -> list[Match]:
    out = []
    for el in parse_elements(html):
        if not el.kind_ok(action):
            continue
        sels = el.selectors()
        if not sels:
            continue
        score = max((similarity(target, n) for n in el.names()), default=0.0)
        out.append(Match(sels[0], score, el))
    out.sort(key=lambda m: m.score, reverse=True)
    return out


def resolve(html: str, target: str, action: str, exclude: set[str] = frozenset()) -> Match | None:
    """Meilleur élément pour la cible, ou None si rien d'assez ressemblant / ambigu."""
    cands = [c for c in candidates(html, target, action) if c.score >= MIN_SCORE]
    for c in cands:
        alt = [s for s in c.element.selectors() if s not in exclude]
        if alt:
            c.selector = alt[0]
    cands = [c for c in cands if c.selector not in exclude]
    if not cands:
        return None
    best = cands[0]
    # Deux candidats quasi identiques : on refuse de deviner.
    if len(cands) > 1 and best.score - cands[1].score < 0.05:
        return None
    return best


_SEL_ID = re.compile(r'^#([\w-]+)$')
_SEL_NAME = re.compile(r'^(\w+)\[name="((?:[^"\\]|\\.)*)"\]$')
_SEL_TEXT = re.compile(r'^(button|a):has-text\("((?:[^"\\]|\\.)*)"\)$')
_SEL_SUBMIT = re.compile(r'^input\[type="submit"\]\[value="((?:[^"\\]|\\.)*)"\]$')


def _unq(s: str) -> str:
    return re.sub(r"\\(.)", r"\1", s)


def selector_matches(html: str, selector: str) -> bool | None:
    """True/False si le sélecteur trouve un élément dans l'instantané ; None si forme inconnue."""
    els = parse_elements(html)
    if m := _SEL_ID.match(selector):
        return any(e.attrs.get("id") == m.group(1) for e in els)
    if m := _SEL_NAME.match(selector):
        return any(e.tag == m.group(1) and e.attrs.get("name") == _unq(m.group(2)) for e in els)
    if m := _SEL_TEXT.match(selector):
        needle = normalize(_unq(m.group(2)))
        return any(e.tag == m.group(1) and needle in normalize(e.text) for e in els)
    if m := _SEL_SUBMIT.match(selector):
        return any(e.tag == "input" and e.type == "submit" and e.attrs.get("value") == _unq(m.group(1)) for e in els)
    return None
