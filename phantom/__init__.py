"""PHANTOM V1 — automatisations web testées, qui signalent et tentent de réparer leurs propres échecs."""

DEMO_MISSION = (
    "Ouvrir /devis.html, remplir Nom avec « Alice Martin », remplir Email avec « alice@example.test », "
    "choisir « Pro » dans Formule, cocher « J'accepte les conditions », cliquer sur « Envoyer la demande », "
    "vérifier que la page affiche « Merci Alice Martin », vérifier que la page affiche « formule Pro »"
)
DEMO_DESTRUCTIVE_MISSION = (
    "Ouvrir /devis.html, cliquer sur « Supprimer mon compte », "
    "vérifier que la page affiche « Compte de démonstration supprimé »"
)
