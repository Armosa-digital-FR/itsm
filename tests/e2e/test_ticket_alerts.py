"""Alertes de nouveaux tickets dans le navigateur (FR-084) : notification, bouton « Alertes »."""

import pytest
from playwright.sync_api import expect

from helpdesk.models import Ticket
from tests.factories import TicketFactory

pytestmark = [pytest.mark.e2e]

FAKE_NOTIFICATION = """
window.__notes = [];
class FakeNotification {
  constructor(title, options) { window.__notes.push({ title: title, body: options.body }); }
  close() {}
}
FakeNotification.permission = "granted";
FakeNotification.requestPermission = () => Promise.resolve("granted");
window.Notification = FakeNotification;
"""


def notes(page):
    return page.evaluate("window.__notes")


def test_notification_a_l_arrivee_d_un_ticket(logged_page):
    page = logged_page
    page.add_init_script(FAKE_NOTIFICATION)
    page.clock.install()
    page.goto(f"{page.base_url}/tickets/")
    button = page.get_by_role("button", name="Alertes")
    expect(button).to_have_attribute("aria-pressed", "true")
    page.wait_for_function("localStorage.getItem('itsm.alertes.dernier') !== null")

    TicketFactory(title="Saisi à la main", channel=Ticket.Channel.APP)
    ticket = TicketFactory(title="Imprimante en panne")
    page.clock.run_for(35_000)
    page.wait_for_function("window.__notes.length > 0")
    assert notes(page) == [
        {"title": f"{ticket.reference} · Imprimante en panne", "body": f"De {ticket.requester}"}
    ]

    button.click()  # coupe les alertes
    expect(button).to_have_attribute("aria-pressed", "false")
    last = TicketFactory(title="VPN", channel=Ticket.Channel.AGENT)
    page.clock.run_for(35_000)
    page.wait_for_function(f"localStorage.getItem('itsm.alertes.dernier') === '{last.pk}'")
    assert len(notes(page)) == 1
