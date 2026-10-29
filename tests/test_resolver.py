from phantom.resolver import resolve, selector_matches


def test_resolves_by_label_on_original_site(demo_html):
    html = demo_html("v1")
    assert resolve(html, "Nom", "fill").selector == "#nom"
    assert resolve(html, "Email", "fill").selector == "#email"
    assert resolve(html, "Formule", "select").selector == "#formule"
    assert resolve(html, "J'accepte les conditions", "check").selector == "#cgu"
    assert resolve(html, "Envoyer la demande", "click").selector == "#envoyer"


def test_resolves_after_redesign_with_changed_button_text(demo_html):
    html = demo_html("v2")
    assert resolve(html, "Nom", "fill").selector == "#customer-name"
    m = resolve(html, "Envoyer la demande", "click")
    assert m.selector == "#submit-btn" and 0.6 <= m.score < 1.0


def test_never_picks_the_delete_button_for_submit(demo_html):
    for v in ("v1", "v2"):
        assert "supprim" not in resolve(demo_html(v), "Envoyer la demande", "click").selector


def test_action_kind_filters_candidates(demo_html):
    # « Formule » est un <select> : il ne doit pas être proposé pour une saisie.
    m = resolve(demo_html("v1"), "Formule", "fill")
    assert m is None or m.selector != "#formule"


def test_unknown_target_returns_none(demo_html):
    assert resolve(demo_html("v1"), "Numéro de carte bancaire", "fill") is None


def test_ambiguous_targets_are_refused():
    html = '<label for="a">Email</label><input id="a"><label for="b">Email</label><input id="b">'
    assert resolve(html, "Email", "fill") is None


def test_exclude_forces_alternative_selector():
    html = '<label for="x">Nom</label><input id="x" name="nom">'
    assert resolve(html, "Nom", "fill", exclude={"#x"}).selector == 'input[name="nom"]'


def test_selector_matches(demo_html):
    v1, v2 = demo_html("v1"), demo_html("v2")
    assert selector_matches(v1, "#nom") is True
    assert selector_matches(v2, "#nom") is False
    assert selector_matches(v2, 'button:has-text("Envoyer ma demande")') is True
    assert selector_matches(v2, "div > span.x") is None
