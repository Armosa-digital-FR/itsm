"""Copie d'une réponse au demandeur depuis la fiche ticket (FR-014h)."""

import pytest
from playwright.sync_api import expect

from helpdesk.models import EmailMessage
from tests.factories import DirectoryUserFactory, TicketFactory

pytestmark = [pytest.mark.e2e]


def test_ajouter_et_retirer_des_personnes_en_copie(logged_page):
    page = logged_page
    DirectoryUserFactory(display_name="Paul Chef", email="paul.chef@armosa.test")
    ticket = TicketFactory(title="Écran noir")
    page.goto(f"{page.base_url}/tickets/{ticket.number}/")
    page.wait_for_load_state()
    cc = page.get_by_label("Copie (Cc)")
    expect(cc).to_be_hidden()  # note interne par défaut
    page.get_by_text("Répondre au demandeur").click()
    expect(cc).to_be_visible()

    cc.fill("paul")
    expect(page.locator("[data-cc-add]")).to_have_count(1)
    cc.press("Enter")
    cc.fill("erreur@exemple.fr")
    expect(page.locator("[data-cc-add]")).to_contain_text("Ajouter erreur@exemple.fr")
    cc.press("Enter")
    chips = page.locator(".cc-chip")
    expect(chips).to_have_text(["paul.chef@armosa.test×", "erreur@exemple.fr×"])
    page.get_by_role("button", name="Retirer erreur@exemple.fr de la copie").click()
    cc.press_sequentially("presta@exemple.fr")  # envoyé sans Entrée : ajouté quand même

    page.locator(".composer .rich-area").click()
    page.keyboard.type("Je mets Paul en copie.")
    page.get_by_role("button", name="Envoyer la réponse").click()
    expect(page.locator(".messages")).to_contain_text("copie : paul.chef@armosa.test")
    message = EmailMessage.objects.get(kind=EmailMessage.Kind.NOTE_EXTERNE)
    assert message.cc_addresses == ["paul.chef@armosa.test", "presta@exemple.fr"]
    expect(page.locator(".msg").last).to_contain_text(
        "Copie : paul.chef@armosa.test, presta@exemple.fr"
    )
