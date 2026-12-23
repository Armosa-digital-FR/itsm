"""Arrivée d'un employé : déclaration puis checklist cochée par un technicien (FR-091, FR-094)."""

import importlib

import pytest
from playwright.sync_api import expect

from onboarding.models import Movement, StepTemplate
from tests.factories import DirectoryUserFactory, SiteFactory

pytestmark = [pytest.mark.e2e]

defaults = importlib.import_module("onboarding.migrations.0004_logiciels_boites_etapes_differees")


def test_declarer_une_arrivee_et_cocher_la_checklist(logged_page):
    page = logged_page
    StepTemplate.objects.all().delete()  # base vidée ou non selon l'ordre des tests
    for label, condition, order, months in defaults.ARRIVEE:
        StepTemplate.objects.create(
            kind="arrivee", label=label, condition=condition, order=order, delay_months=months
        )
    site = SiteFactory(name="Rennes", subsidiary__name="Armosa Élevage")
    DirectoryUserFactory(display_name="Dominique Bernard", department="Direction")

    page.goto(f"{page.base_url}/arrivees-departs/")
    page.get_by_role("link", name="Déclarer une arrivée").click()
    page.get_by_role("button", name="Déclarer l'arrivée").click()
    expect(page.get_by_role("alert")).to_contain_text("corrigez les champs signalés")

    page.get_by_role("textbox", name="Prénom", exact=True).fill("Léon")
    page.get_by_role("textbox", name="Nom", exact=True).fill("Marchand")
    page.get_by_role("textbox", name="Fonction", exact=True).fill("Comptable")
    page.get_by_role("combobox", name="Département", exact=True).fill("Comptabilité")
    page.get_by_role("combobox", name="Société", exact=True).select_option(label="Armosa Élevage")
    page.get_by_role("combobox", name="Rattaché au site de", exact=True).select_option(
        label=site.name
    )
    page.get_by_role("textbox", name="Date d'entrée en fonction", exact=True).fill("2027-01-04")
    page.get_by_label("Rechercher le N+1").fill("Domi")
    page.get_by_role("button", name="Dominique Bernard").click()
    for question, answer in (
        ("Besoin d'un PC portable", "Oui"),
        ("Besoin d'un écran en plus", "Non"),
        ("Besoin d'un téléphone portable", "Non"),
    ):
        page.get_by_role("group", name=question).get_by_label(answer).check()
    expect(page.get_by_label("Microsoft (suite Office)")).to_be_checked()  # cochés d'office
    expect(page.get_by_label("Claude")).to_be_checked()
    page.get_by_label("Sage X3").check()
    page.get_by_role("button", name="Déclarer l'arrivée").click()

    expect(page.get_by_role("heading", level=1)).to_have_text("Arrivée de Léon Marchand")
    checklist = page.locator("#checklist")
    expect(checklist).to_contain_text("0 étape faite sur 7")
    step = page.get_by_role("checkbox", name="Attribuer la licence Sage X3")
    step.click()
    expect(step).to_have_attribute("aria-checked", "true")
    expect(checklist).to_contain_text("1 étape faite sur 7")
    expect(checklist).to_contain_text("Hugo Girard")
    movement = Movement.objects.get()
    assert movement.assignee == page.technician  # cocher, c'est prendre le dossier
