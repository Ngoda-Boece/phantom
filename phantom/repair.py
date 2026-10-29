"""Propose des corrections après une tentative échouée.

Règle d'or : une réparation ne modifie que le COMMENT (sélecteurs), jamais le
QUOI (actions, valeurs saisies, résultats attendus). Un résultat attendu non
obtenu n'est donc jamais « réparé » : il est signalé pour vérification humaine.
"""
import copy
from dataclasses import dataclass, field
from pathlib import Path

from .resolver import resolve, selector_matches

REPAIRABLE = {"selector_not_found", "target_not_found"}


@dataclass
class RepairProposal:
    plan: dict | None
    changes: list[dict] = field(default_factory=list)
    reason: str = ""

    @property
    def ok(self) -> bool:
        return self.plan is not None and bool(self.changes)


def _frozen(plan: dict) -> list:
    """Partie du plan qu'une réparation n'a pas le droit de toucher."""
    return [[{k: v for k, v in s.items() if k != "selector"} for s in plan["steps"]], plan["expectations"]]


def propose(plan: dict, steps_log: dict | None, workdir: Path) -> RepairProposal:
    if not steps_log:
        return RepairProposal(None, reason="Aucun journal d'exécution : rien à analyser.")
    failed = next((s for s in steps_log["steps"] if s["status"] in ("failed", "blocked")), None)
    if failed is None:
        return RepairProposal(None, reason="Toutes les étapes ont réussi mais un résultat attendu n'est pas obtenu. "
                                           "PHANTOM ne modifie jamais les résultats attendus : vérification humaine requise.")
    if failed["status"] == "blocked":
        return RepairProposal(None, reason=f"Action bloquée par les garde-fous : {failed.get('error')}")
    if failed.get("error_kind") not in REPAIRABLE:
        return RepairProposal(None, reason=f"Échec non réparable automatiquement ({failed.get('error_kind')}) : {failed.get('error')}")
    snap = failed.get("snapshot")
    if not snap or not (Path(workdir) / snap).exists():
        return RepairProposal(None, reason="Pas d'instantané de la page au moment de l'échec.")
    html = (Path(workdir) / snap).read_text(encoding="utf-8")

    new_plan = copy.deepcopy(plan)
    changes = []
    idx = failed["index"]
    step = new_plan["steps"][idx]
    old = step.get("selector")
    match = resolve(html, step["target"], step["action"], exclude={old} if old else frozenset())
    if not match:
        return RepairProposal(None, reason=f"Cible « {step['target']} » introuvable (ou ambiguë) dans la page actuelle.")
    step["selector"] = match.selector
    changes.append({"step": idx + 1, "target": step["target"], "old": old, "new": match.selector,
                    "score": round(match.score, 2), "why": failed.get("error_kind")})

    # Réparation anticipée : étapes suivantes dont le sélecteur a disparu de la même page.
    # On s'arrête au premier changement de page possible (navigation ou clic).
    for j in range(idx + 1, len(new_plan["steps"])):
        s = new_plan["steps"][j]
        if s["action"] == "goto" or new_plan["steps"][j - 1]["action"] == "click":
            break
        sel = s.get("selector")
        if sel and selector_matches(html, sel) is False:
            m = resolve(html, s["target"], s["action"], exclude={sel})
            if m:
                s["selector"] = m.selector
                changes.append({"step": j + 1, "target": s["target"], "old": sel, "new": m.selector,
                                "score": round(m.score, 2), "why": "anticipée (sélecteur absent de la page)"})

    if _frozen(new_plan) != _frozen(plan):
        raise RuntimeError("une réparation a modifié autre chose que des sélecteurs")
    return RepairProposal(new_plan, changes, reason=f"{len(changes)} sélecteur(s) corrigé(s)")
