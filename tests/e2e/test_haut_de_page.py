"""Bouton « Haut de page » sur une fiche ticket longue (FR-086)."""

import pytest
from playwright.sync_api import expect

from helpdesk.models import TicketNote
from tests.factories import TicketFactory

pytestmark = [pytest.mark.e2e]


def test_remonter_en_haut_d_un_long_ticket(logged_page):
    page = logged_page
    ticket = TicketFactory(title="Fil très long")
    for n in range(30):
        TicketNote.objects.create(
            ticket=ticket,
            visibility=TicketNote.Visibility.INTERNE,
            direction=TicketNote.Direction.INTERNE,
            author=page.technician,
            body_text=f"Message {n}\n" + "Ligne de suivi.\n" * 6,
        )
    page.set_viewport_size({"width": 1280, "height": 800})
    page.goto(f"{page.base_url}/tickets/{ticket.number}/")
    page.wait_for_load_state()
    button = page.get_by_role("button", name="Haut de page")
    expect(button).to_be_hidden()  # en haut de page : inutile

    page.mouse.wheel(0, 3000)
    expect(button).to_be_visible()
    button.click()
    page.wait_for_function("window.scrollY === 0")
    expect(button).to_be_hidden()
