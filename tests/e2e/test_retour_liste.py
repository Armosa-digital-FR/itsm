"""Retour à la liste après une modification : la liste est à jour sans la recharger."""

import pytest
from playwright.sync_api import expect

from tests.factories import AccountFactory, TicketFactory

pytestmark = [pytest.mark.e2e]


def test_retour_a_la_liste_apres_reaffectation(logged_page):
    page = logged_page
    AccountFactory(directory_user__display_name="Zoé Bonnet")
    ticket = TicketFactory(title="Imprimante en panne", assignee=page.technician)
    page.goto(f"{page.base_url}/tickets/?onglet=tous")
    page.get_by_label("Recherche").fill("Imprimante")  # liste filtrée : URL poussée par HTMX
    row = page.locator("tr", has_text="Imprimante en panne")
    expect(row).to_contain_text("Hugo Girard")

    row.get_by_role("link", name=ticket.reference).click()
    page.wait_for_load_state()
    page.locator("summary", has_text="Réaffecter").click()
    page.get_by_label("Technicien").select_option(label="Zoé Bonnet")
    page.get_by_role("button", name="Réaffecter").click()
    expect(page.locator(".messages")).to_be_visible()

    page.go_back()
    expect(page.locator("tr", has_text="Imprimante en panne")).to_contain_text("Zoé Bonnet")
