"""Alertes de nouveaux tickets (FR-084) et centre de notifications de l'en-tête (FR-084a)."""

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
    button = page.get_by_role("button", name="Notifications")
    expect(button).to_have_attribute("data-sound", "on")
    page.wait_for_function("localStorage.getItem('itsm.alertes.dernier') !== null")

    TicketFactory(title="Saisi à la main", channel=Ticket.Channel.APP)
    ticket = TicketFactory(title="Imprimante en panne")
    page.clock.run_for(35_000)
    page.wait_for_function("window.__notes.length > 0")
    assert notes(page) == [
        {"title": f"{ticket.reference} · Imprimante en panne", "body": f"De {ticket.requester}"}
    ]
    expect(button.locator("[data-notifs-count]")).to_have_text("1")

    button.click()  # le centre de notifications porte l'interrupteur
    switch = page.get_by_label("Son et notification Windows")
    switch.uncheck()
    expect(button).to_have_attribute("data-sound", "off")
    last = TicketFactory(title="VPN", channel=Ticket.Channel.AGENT)
    page.clock.run_for(35_000)
    page.wait_for_function(f"localStorage.getItem('itsm.alertes.dernier') === '{last.pk}'")
    assert len(notes(page)) == 1


def test_centre_de_notifications(logged_page):
    page = logged_page
    page.add_init_script(FAKE_NOTIFICATION)
    old = TicketFactory(title="Écran noir")
    page.goto(f"{page.base_url}/")
    page.evaluate(
        "fetch('/notifications/lues/', {method: 'POST', body: new URLSearchParams("
        f"{{jusqu_a: '{old.pk}'}}), headers: {{'X-CSRFToken': richCsrf()}}}})"
    )
    TicketFactory(title="Saisi à la main", channel=Ticket.Channel.APP)
    fresh = TicketFactory(title="Imprimante en panne")
    page.reload()
    button = page.get_by_role("button", name="Notifications")
    expect(button.locator("[data-notifs-count]")).to_have_text("1")

    button.click()
    panel = page.get_by_role("region", name="Notifications")
    expect(panel).to_be_visible()
    items = panel.locator(".notif-list li")
    expect(items).to_have_count(2)
    expect(items.first).to_have_class("is-unread")
    expect(items.first).to_contain_text(f"{fresh.reference} Imprimante en panne")
    expect(items.nth(1)).not_to_have_class("is-unread")
    expect(button.locator("[data-notifs-count]")).to_be_hidden()  # ouvert = lu

    page.keyboard.press("Escape")
    expect(panel).to_be_hidden()
    expect(button).to_be_focused()
    button.click()
    expect(panel.locator(".is-unread")).to_have_count(0)
    panel.get_by_role("link", name=f"{old.reference} Écran noir").click()
    expect(page).to_have_url(f"{page.base_url}/tickets/{old.number}/")


def test_notification_d_une_arrivee_a_gerer(logged_page):
    """FR-098 : une arrivée déclarée par les RH sonne comme un nouveau ticket."""
    from onboarding.alerts import raise_alert
    from onboarding.models import MovementAlert
    from tests.factories import ArrivalFactory

    page = logged_page
    page.add_init_script(FAKE_NOTIFICATION)
    page.clock.install()
    page.goto(f"{page.base_url}/tickets/")
    page.wait_for_function("localStorage.getItem('itsm.alertes.dossiers') !== null")

    movement = ArrivalFactory(given_name="Léa", surname="Arrive")
    raise_alert(movement, MovementAlert.Kind.DECLARATION)
    page.clock.run_for(35_000)
    page.wait_for_function("window.__notes.length > 0")
    assert notes(page) == [
        {
            "title": f"Arrivée à préparer : Léa Arrive le {movement.effective_date:%d/%m/%Y}",
            "body": movement.reference,
        }
    ]
