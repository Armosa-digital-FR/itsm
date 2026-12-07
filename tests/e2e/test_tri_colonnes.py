"""Tri par clic sur l'en-tête de la liste des tickets, conservé par les filtres (FR-085)."""

import pytest
from playwright.sync_api import expect

from helpdesk.models import Ticket
from tests.factories import TicketFactory

pytestmark = [pytest.mark.e2e]


def test_trier_puis_filtrer(logged_page):
    page = logged_page
    TicketFactory(title="Badge", priority=Ticket.Priority.HAUTE)
    TicketFactory(title="Écran", priority=Ticket.Priority.HAUTE)
    TicketFactory(title="Zone wifi", priority=Ticket.Priority.BASSE)
    page.goto(f"{page.base_url}/tickets/?onglet=tous")
    page.wait_for_load_state()
    titles = page.locator("#ticket-table tbody td:nth-child(2) > a")
    header = page.locator("#ticket-table th", has_text="Titre")

    page.get_by_role("link", name="Titre").click()
    expect(header).to_have_attribute("aria-sort", "ascending")
    expect(titles).to_have_text(["Badge", "Écran", "Zone wifi"])
    page.get_by_role("link", name="Titre").click()
    expect(header).to_have_attribute("aria-sort", "descending")
    expect(titles).to_have_text(["Zone wifi", "Écran", "Badge"])
    assert "tri=-titre" in page.url

    page.get_by_label("Priorité").select_option("haute")  # le filtre garde le tri
    expect(titles).to_have_text(["Écran", "Badge"])
    assert "tri=-titre" in page.url and "priority=haute" in page.url
