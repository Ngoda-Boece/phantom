"""Détection des actions destructives ou engageantes (suppression, paiement...).

Utilisé à deux moments :
- à l'analyse de la mission (le plan est marqué « approbation requise ») ;
- à l'exécution, juste avant chaque clic, sur le texte réel de l'élément ciblé
  (une réparation pourrait sinon rediriger un clic vers un bouton dangereux).
"""
import re
import unicodedata

DESTRUCTIVE_PATTERNS = [
    r"supprim", r"effac", r"detrui", r"\bvider\b", r"resili", r"annuler (mon|le|la) (compte|abonnement|commande)",
    r"pa(y|i)e", r"paiement", r"payer", r"virement", r"acheter", r"achat", r"commander", r"regler",
    r"delete", r"remove", r"destroy", r"erase", r"\bdrop\b", r"purge", r"wipe",
    r"\bpay\b", r"payment", r"checkout", r"purchase", r"\bbuy\b", r"transfer", r"unsubscribe",
]
_REGEX = re.compile("|".join(DESTRUCTIVE_PATTERNS))


def normalize(text: str) -> str:
    text = unicodedata.normalize("NFKD", text or "")
    text = "".join(c for c in text if not unicodedata.combining(c))
    return re.sub(r"\s+", " ", text.lower()).strip()


def destructive_reason(text: str) -> str | None:
    """Retourne le motif détecté si le texte décrit une action destructive, sinon None."""
    m = _REGEX.search(normalize(text))
    return m.group(0) if m else None


def is_destructive(text: str) -> bool:
    return destructive_reason(text) is not None
