"""Collage d'un texte contenant des images dans l'éditeur enrichi (FR-014c)."""

import base64

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from playwright.sync_api import expect

from helpdesk.models import TicketNote
from helpdesk.services.tickets import save_files
from tests.factories import TicketFactory

pytestmark = [pytest.mark.e2e]

PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg=="
)
PASTE = """
([html, file]) => {
  const data = new DataTransfer();
  data.setData("text/html", html);
  data.setData("text/plain", "texte seul");
  if (file) data.items.add(new File([Uint8Array.from(atob(file), c => c.charCodeAt(0))],
                                    "secours.png", { type: "image/png" }));
  const area = document.querySelector(".composer .rich-area");
  area.focus();
  const init = { clipboardData: data, bubbles: true, cancelable: true };
  area.dispatchEvent(new ClipboardEvent("paste", init));
}
"""


def test_coller_texte_et_images(logged_page):
    page = logged_page
    source = TicketFactory(title="Ticket source")
    save_files(source, [SimpleUploadedFile("capture.png", PNG, content_type="image/png")])
    stored = source.attachments.get()
    ticket = TicketFactory(title="Ticket cible")
    page.goto(f"{page.base_url}/tickets/{ticket.number}/")
    area = page.locator(".composer .rich-area")
    expect(area).to_be_visible()

    data_url = "data:image/png;base64," + base64.b64encode(PNG).decode()
    html = (
        "<html><head><style>p{color:red}</style></head><body>"
        "<p>Étape 1 : ouvrir <b>Paramètres</b></p>"
        f'<p><img src="{data_url}" alt="intégrée"></p>'
        "<p>Étape 2 : capture d'un autre ticket</p>"
        f'<img src="{page.base_url}/attachments/{stored.pk}/" alt="autre ticket">'
        "<div>Étape 3 : image d'Outlook</div>"
        '<img src="cid:image001.png@01DA" alt="outlook">'
        "<div>Fin</div></body></html>"
    )
    page.evaluate(PASTE, [html, base64.b64encode(PNG).decode()])

    # Trois images à leur place (la 3e vient de l'image fournie à part par le presse-papiers).
    expect(area.locator("img")).to_have_count(3)
    expect(area.locator(".rich-pending")).to_have_count(0)
    assert area.evaluate(
        "a => Array.from(a.querySelectorAll('img')).every(i => i.src.startsWith('data:image/png'))"
    )
    text = area.inner_text()
    assert "Étape 1 : ouvrir Paramètres" in text and "Fin" in text and "color" not in text
    assert area.evaluate("a => a.querySelector('b, p, style') === null")  # sans mise en forme

    page.get_by_role("button", name="Enregistrer la note").click()
    expect(page.locator(".msg img")).to_have_count(3)
    note = TicketNote.objects.get(ticket=ticket)
    assert note.attachments.count() == 3 and "Étape 2" in note.body_text
    # Retours à la ligne en vrais <br> : conservés à l'affichage et dans les e-mails.
    assert "<br>" in note.body_html and "Étape 1 : ouvrir Paramètres\n" in note.body_text


def test_image_inaccessible_signalee(logged_page):
    page = logged_page
    ticket = TicketFactory()
    page.goto(f"{page.base_url}/tickets/{ticket.number}/")
    area = page.locator(".composer .rich-area")
    expect(area).to_be_visible()
    html = '<p>Voir capture</p><img src="file:///C:/Users/x/clip_image001.png"><p>Merci</p>'
    page.evaluate(PASTE, [html, None])
    expect(page.locator(".composer .rich-error")).to_contain_text("1 image n'a pas pu être copiée")
    expect(area.locator("img")).to_have_count(0)
    assert "Voir capture" in area.inner_text() and "Merci" in area.inner_text()


def test_image_d_un_autre_site_recuperee_par_le_serveur(logged_page, monkeypatch):
    """Ex. une description Atera : le navigateur ne peut pas lire l'image, le serveur oui."""
    from helpdesk.services import remote_image

    asked = []

    def fetch(url, client=None):
        asked.append(url)
        return remote_image.RemoteImage("image/png", PNG)

    monkeypatch.setattr(remote_image, "fetch", fetch)
    page = logged_page
    ticket = TicketFactory()
    page.goto(f"{page.base_url}/tickets/{ticket.number}/")
    area = page.locator(".composer .rich-area")
    expect(area).to_be_visible()
    html = '<p>Description Atera</p><img src="https://app.atera.test/img/1.png" alt="atera">'
    page.evaluate(PASTE, [html, None])
    expect(area.locator("img[alt=atera]")).to_have_count(1)
    expect(page.locator(".composer .rich-error")).to_be_hidden()
    assert area.locator("img").get_attribute("src").startswith("data:image/png;base64,")
    assert asked == ["https://app.atera.test/img/1.png"]
