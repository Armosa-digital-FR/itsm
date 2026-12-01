"""Fiche licence : personnes ajoutées par recherche plutôt que dans une longue liste (FR-064c)."""

import pytest
from playwright.sync_api import expect

from tests.factories import DirectoryUserFactory, LicenceFactory, SubsidiaryFactory

pytestmark = [pytest.mark.e2e]


def test_ajout_et_retrait_par_recherche(logged_page):
    page = logged_page
    elevage = SubsidiaryFactory(name="Armosa Élevage")
    camille = DirectoryUserFactory(
        display_name="Camille Martin", email="camille.martin@armosa.test", subsidiary=elevage
    )
    DirectoryUserFactory(display_name="Camille Petit", email="c.petit@armosa.test")
    julie = DirectoryUserFactory(
        display_name="Julie Conseil", email="julie@exemple.fr", subsidiary=None, site=None
    )
    hugo = DirectoryUserFactory(display_name="Hugo Girard")
    licence = LicenceFactory(name="Claude", seats=5)
    licence.assigned_users.add(hugo)
    page.goto(f"{page.base_url}/licences/{licence.pk}/")

    search = page.get_by_label("Utilisateurs")
    expect(page.locator("#id_assigned_users")).to_be_hidden()
    chips = page.locator(".multi-pick-chip")
    expect(chips).to_have_text(["Hugo Girard×"])

    # Recherche sans accents, sur plusieurs mots, nom ou e-mail ; détail affiché.
    search.fill("cami mart")
    options = page.locator("#id_assigned_users_menu [role=option]")
    expect(options).to_have_count(1)
    expect(options.first).to_contain_text("camille.martin@armosa.test · Armosa Élevage")
    search.press("Enter")  # choisit, n'envoie pas le formulaire
    expect(search).to_have_value("")

    search.fill("exemple.fr")
    expect(options.first).to_contain_text("Invités")
    options.first.click()

    page.get_by_role("button", name="Retirer Hugo Girard").click()
    expect(chips).to_have_text(["Camille Martin×", "Julie Conseil×"])

    page.get_by_role("button", name="Enregistrer").click()
    expect(page.locator(".messages, [role=status]").first).to_contain_text("Licence mise à jour")
    assert set(licence.assigned_users.all()) == {camille, julie}
