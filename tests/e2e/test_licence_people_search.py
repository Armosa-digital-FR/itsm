"""Licence : personnes ajoutées par recherche dans le tableau, en direct (FR-064c)."""

import pytest
from playwright.sync_api import expect

from inventory.models import Licence
from tests.factories import DirectoryUserFactory, SubsidiaryFactory

pytestmark = [pytest.mark.e2e]


def search(page, text):
    """Tape une recherche une fois le champ pris en charge par HTMX (il est remplacé après
    chaque ajout : une saisie trop rapide ne déclencherait aucune requête)."""
    field = page.get_by_label("Ajouter une personne")
    expect(field).to_be_visible()
    page.wait_for_function(
        "() => { const el = document.querySelector('#people-add-q');"
        " return !!(el && el['htmx-internal-data'] && el['htmx-internal-data'].initHash); }"
    )
    field.fill(text)
    return field


def rows(page):
    return page.locator("#licence-holders-table tbody tr td:first-child")


def test_creation_puis_fiche(logged_page):
    page = logged_page
    elevage = SubsidiaryFactory(name="Armosa Élevage")
    camille = DirectoryUserFactory(
        display_name="Camille Martin", email="camille.martin@armosa.test", subsidiary=elevage
    )
    DirectoryUserFactory(display_name="Camille Petit", email="c.petit@armosa.test")
    julie = DirectoryUserFactory(
        display_name="Julie Conseil", email="julie@exemple.fr", subsidiary=None, site=None
    )
    hugo = DirectoryUserFactory(display_name="Hector Vidal", subsidiary=elevage)
    page.goto(f"{page.base_url}/licences/new/")

    # Création : recherche sans accents sur plusieurs mots ; Entrée prend la 1re suggestion.
    add = page.get_by_label("Ajouter une personne")
    add.fill("cami mart")
    expect(page.locator(".people-add-result")).to_have_count(1)
    expect(page.locator(".people-add-result")).to_contain_text("Armosa Élevage")
    add.press("Enter")
    expect(rows(page)).to_have_text(["Camille Martin"])
    add = page.get_by_label("Ajouter une personne")
    expect(add).to_be_focused()  # on enchaîne
    add.fill("exemple.fr")
    expect(page.locator(".people-add-result")).to_have_count(1)
    add.press("ArrowDown")
    page.keyboard.press("Enter")
    expect(rows(page)).to_have_text(["Camille Martin", "Julie Conseil"])
    expect(page.locator(".people-groups")).to_contain_text("Invités")
    page.get_by_role("button", name="Retirer Camille Martin").click()
    expect(rows(page)).to_have_text(["Julie Conseil"])
    assert not Licence.objects.exists()

    page.get_by_label("Nom", exact=True).fill("Claude")
    page.get_by_label("Nombre de postes").fill("2")
    page.get_by_role("button", name="Créer la licence").click()
    expect(page.get_by_role("heading", level=1)).to_have_text("Claude")
    page.wait_for_load_state()  # HTMX (script différé) prêt avant de taper dans la recherche
    licence = Licence.objects.get()
    assert list(licence.assigned_users.all()) == [julie]

    # Fiche : chaque ajout est enregistré tout de suite ; compteur et historique suivent.
    search(page, "hector")
    page.locator(".people-add-result").first.click()
    expect(rows(page)).to_have_text(["Hector Vidal", "Julie Conseil"])
    expect(page.locator("#licence-state")).to_contain_text("2 / 2 postes")
    expect(page.locator("#licence-events")).to_contain_text("ajout de Hector Vidal")
    search(page, "camille m")
    page.locator(".people-add-result").first.click()
    expect(page.locator("#licence-state")).to_contain_text("Dépassement")
    assert set(licence.assigned_users.all()) == {julie, hugo, camille}

    page.get_by_role("link", name="Invités").click()
    expect(rows(page)).to_have_text(["Julie Conseil"])
    page.get_by_role("button", name="Retirer Julie Conseil").click()
    expect(page.locator("#licence-state")).to_contain_text("2 / 2 postes")
    assert set(licence.assigned_users.all()) == {hugo, camille}
