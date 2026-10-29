import pytest

from phantom.safety import is_destructive


@pytest.mark.parametrize("text", ["Supprimer mon compte", "EFFACER les données", "Payer 49 €", "Confirmer le paiement",
                                  "Delete account", "Buy now", "Effectuer un virement", "Résilier l'abonnement"])
def test_destructive(text):
    assert is_destructive(text)


@pytest.mark.parametrize("text", ["Envoyer la demande", "J'accepte les conditions", "Nom", "Afficher la page",
                                  "Liste des providers", "Menu dropdown"])
def test_not_destructive(text):
    assert not is_destructive(text)
