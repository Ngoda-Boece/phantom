"""Transforme une mission en langage naturel (français) en plan structuré.

Analyse volontairement déterministe : chaque phrase doit correspondre à une
action connue, sinon la mission est refusée avec la liste des phrases non
comprises (aucune phrase n'est ignorée silencieusement).

Exemple :
    Ouvrir /devis.html, remplir Nom avec « Alice », cliquer sur « Envoyer »,
    vérifier que la page affiche « Merci Alice »
"""
import re
from dataclasses import dataclass, field

from .safety import destructive_reason

_QUOTES = [
    re.compile(r"«\s*(.*?)\s*»"),
    re.compile(r"“(.*?)”"),
    re.compile(r'"(.*?)"'),
    re.compile(r"(?<![\w])'([^']*)'(?![\w])"),
]
_SPLIT = re.compile(r"\s*(?:[,;\n]|\bpuis\b|\bensuite\b)\s*", re.I)

_V = r"v[ée]rifie[rz]?"
_PATTERNS = [
    ("goto", re.compile(r"^(?:aller|va|ouvrir|ouvre|naviguer|navigue|visiter|visite)\s+(?:sur\s+|vers\s+|à\s+|a\s+)?(?:la page\s+)?(?P<url>\S+)$", re.I)),
    ("fill", re.compile(r"^(?:remplir|remplis|renseigner|renseigne)\s+(?:le champ\s+|la zone\s+)?(?P<target>.+?)\s+avec\s+(?P<value>.+)$", re.I)),
    ("fill", re.compile(r"^(?:saisir|saisis|taper|tape|[ée]crire|[ée]cris|entrer|entre)\s+(?P<value>.+?)\s+dans\s+(?:le champ\s+|la zone\s+)?(?P<target>.+)$", re.I)),
    ("select", re.compile(r"^(?:choisir|choisis|s[ée]lectionner|s[ée]lectionne)\s+(?P<value>.+?)\s+dans\s+(?:la liste\s+|le champ\s+)?(?P<target>.+)$", re.I)),
    ("check", re.compile(r"^(?:cocher|coche)\s+(?:la case\s+)?(?P<target>.+)$", re.I)),
    ("click", re.compile(r"^(?:cliquer|clique|appuyer|appuie)\s+(?:sur\s+)?(?:le bouton\s+|le lien\s+)?(?P<target>.+)$", re.I)),
    ("expect_title", re.compile(rf"^{_V}\s+que\s+le titre(?: de la page)?\s+(?:est|contient)\s+(?P<value>.+)$", re.I)),
    ("expect_url", re.compile(rf"^{_V}\s+que\s+l['’](?:url|adresse)\s+contient\s+(?P<value>.+)$", re.I)),
    ("expect_text", re.compile(rf"^{_V}\s+que\s+(?:la page|le texte|l['’][ée]cran)?\s*(?:affiche|contient|montre)\s+(?P<value>.+)$", re.I)),
    ("expect_text", re.compile(rf"^{_V}\s+la pr[ée]sence de\s+(?P<value>.+)$", re.I)),
]


class MissionParseError(ValueError):
    def __init__(self, problems: list[str]):
        super().__init__("; ".join(problems))
        self.problems = problems


@dataclass
class _Protected:
    text: str
    values: list[str] = field(default_factory=list)

    def restore(self, s: str) -> str:
        return re.sub(r"\x00(\d+)\x00", lambda m: self.values[int(m.group(1))], s).strip()


def _protect_quotes(text: str) -> _Protected:
    prot = _Protected(text)
    for rx in _QUOTES:
        def sub(m):
            prot.values.append(m.group(1))
            return f"\x00{len(prot.values) - 1}\x00"
        prot.text = rx.sub(sub, prot.text)
    return prot


def split_clauses(text: str) -> tuple[list[str], _Protected]:
    prot = _protect_quotes(text.strip())
    clauses = []
    for raw in _SPLIT.split(prot.text):
        c = raw.strip().rstrip(".").strip()
        c = re.sub(r"^et\s+", "", c, flags=re.I)
        if c:
            clauses.append(c)
    return clauses, prot


def parse_mission(text: str) -> dict:
    """Retourne le plan ; lève MissionParseError si une phrase n'est pas comprise."""
    clauses, prot = split_clauses(text)
    steps, expectations, problems, warnings, reasons = [], [], [], [], []

    for clause in clauses:
        for kind, rx in _PATTERNS:
            m = rx.match(clause)
            if m:
                break
        else:
            problems.append(f"Phrase non comprise : « {prot.restore(clause)} »")
            continue
        g = {k: prot.restore(v) for k, v in m.groupdict().items()}
        if kind.startswith("expect_") and not g["value"]:
            # Un attendu vide est vrai sur n'importe quelle page : la mission serait « réussie » sans rien vérifier.
            problems.append(f"Résultat attendu vide : « {prot.restore(clause)} »")
            continue
        if kind == "goto":
            steps.append({"action": "goto", "url": g["url"]})
        elif kind.startswith("expect_"):
            expectations.append({"kind": kind[len("expect_"):], "value": g["value"]})
        else:
            step = {"action": kind, "target": g["target"], "selector": None}
            if "value" in g:
                step["value"] = g["value"]
            steps.append(step)
            if kind in ("click", "check") and (why := destructive_reason(g["target"])):
                reasons.append(f"{kind} « {g['target']} » (motif : {why})")

    if steps and steps[0]["action"] != "goto":
        problems.append("La mission doit commencer par la page à ouvrir (ex. « Ouvrir /devis.html »).")
    if not steps:
        problems.append("Aucune action trouvée dans la mission.")
    if problems:
        raise MissionParseError(problems)

    for s in steps:
        if s["action"] == "goto" and re.match(r"^https?://", s["url"], re.I) \
                and not re.match(r"^https?://(127\.0\.0\.1|localhost)(:\d+)?(/|$)", s["url"], re.I):
            warnings.append(f"URL externe « {s['url']} » : elle sera bloquée par le bac à sable (V1 = sites locaux uniquement).")
    if not expectations:
        warnings.append("Aucun résultat attendu : la mission pourra s'exécuter mais jamais être déclarée réussie.")

    return {
        "version": 1,
        "mission": text.strip(),
        "steps": steps,
        "expectations": expectations,
        "requires_approval": bool(reasons),
        "approval_reasons": reasons,
        "warnings": warnings,
    }
