"""Copie (Cc) d'une réponse au demandeur (FR-014h)."""

import json

import httpx
import pytest
import respx
from django.urls import reverse

from core.graph import GRAPH_ROOT, GraphClient
from core.models import Settings
from helpdesk.forms import NoteForm
from helpdesk.mail.outbound import send
from helpdesk.models import EmailMessage, TicketNote
from helpdesk.services import tickets as svc
from tests.factories import DirectoryUserFactory, TicketFactory

pytestmark = pytest.mark.django_db
MAILBOX = "support@armosa.test"


@pytest.fixture(autouse=True)
def conf():
    s = Settings.load()
    s.support_mailboxes = [MAILBOX]
    s.save()


def note_url(ticket):
    return reverse("helpdesk:ticket_note", args=[ticket.number])


def reply(client, ticket, cc, **extra):
    data = {"visibility": "externe", "body": "Bonjour", "cc": cc, **extra}
    return client.post(note_url(ticket), data)


def last_email():
    return EmailMessage.objects.filter(kind=EmailMessage.Kind.NOTE_EXTERNE).latest("created_at")


def test_formulaire_normalise_les_adresses():
    form = NoteForm(
        {
            "visibility": "externe",
            "body": "x",
            "cc": ["Jean@Armosa.test; paul@armosa.test", "<jean@armosa.test>", ""],
        }
    )
    assert form.is_valid()
    assert form.cleaned_data["cc"] == ["jean@armosa.test", "paul@armosa.test"]


def test_formulaire_refuse_une_adresse_invalide():
    form = NoteForm({"visibility": "externe", "body": "x", "cc": ["jean@", "ok@armosa.test"]})
    assert not form.is_valid()
    assert "Adresse e-mail invalide : jean@." in form.errors["cc"]


def test_formulaire_limite_le_nombre():
    form = NoteForm(
        {"visibility": "externe", "body": "x", "cc": [f"p{i}@armosa.test" for i in range(11)]}
    )
    assert not form.is_valid() and "10 personnes en copie au maximum." in form.errors["cc"]


def test_reponse_avec_copie(technician_client):
    ticket = TicketFactory(requester=DirectoryUserFactory(email="camille@armosa.test"))
    response = reply(
        technician_client,
        ticket,
        ["chef@armosa.test", ticket.recipient_email.upper(), MAILBOX, "chef@armosa.test"],
    )
    assert response.status_code == 302
    message = last_email()
    assert message.to_addresses == [ticket.recipient_email]
    # Le demandeur et la boîte support ne sont jamais en copie ; pas de doublon.
    assert message.cc_addresses == ["chef@armosa.test"]
    page = technician_client.get(reverse("helpdesk:ticket_detail", args=[ticket.number]))
    content = page.content.decode()
    assert "Copie : chef@armosa.test" in content


def test_message_de_confirmation(technician_client):
    ticket = TicketFactory()
    response = technician_client.post(
        note_url(ticket),
        {"visibility": "externe", "body": "Bonjour", "cc": ["chef@armosa.test"]},
        follow=True,
    )
    assert "Note envoyée au demandeur (copie : chef@armosa.test)." in response.content.decode()


def test_note_interne_ignore_la_copie(technician_client):
    ticket = TicketFactory()
    technician_client.post(
        note_url(ticket), {"visibility": "interne", "body": "Pour info", "cc": ["x@armosa.test"]}
    )
    assert not EmailMessage.objects.filter(kind=EmailMessage.Kind.NOTE_EXTERNE).exists()
    assert ticket.notes.get().visibility == TicketNote.Visibility.INTERNE


def test_adresse_invalide_reaffiche_la_saisie(technician_client):
    ticket = TicketFactory()
    response = reply(technician_client, ticket, ["chef@armosa.test", "pas-une-adresse"])
    content = response.content.decode()
    assert response.status_code == 422
    assert "Adresse e-mail invalide : pas-une-adresse." in content
    assert 'name="cc" value="chef@armosa.test"' in content
    assert not ticket.notes.exists()


def test_copie_reprise_pour_la_reponse_suivante(technician_client, technician):
    ticket = TicketFactory()
    svc.add_note(ticket, technician, "externe", "Bonjour", cc=["chef@armosa.test"])
    content = technician_client.get(
        reverse("helpdesk:ticket_detail", args=[ticket.number])
    ).content.decode()
    assert 'name="cc" value="chef@armosa.test"' in content
    other = TicketFactory()
    content = technician_client.get(
        reverse("helpdesk:ticket_detail", args=[other.number])
    ).content.decode()
    assert 'name="cc"' not in content


class FakeCredential:
    def get_token(self, scope):
        return type("T", (), {"token": "t", "expires_on": 9_999_999_999})()


@respx.mock
def test_envoi_graph_avec_copie(technician):
    ticket = TicketFactory()
    note = svc.add_note(ticket, technician, "externe", "Bonjour", cc=["chef@armosa.test"])
    draft = respx.post(f"{GRAPH_ROOT}/users/{MAILBOX}/messages").respond(
        201, json={"id": "d1", "internetMessageId": "<s1@graph.test>", "conversationId": "c"}
    )
    respx.post(f"{GRAPH_ROOT}/users/{MAILBOX}/messages/d1/send").respond(202)
    client = GraphClient(credential=FakeCredential(), http=httpx.Client(), sleep=lambda s: None)
    send(note.email_message, client=client)
    payload = json.loads(draft.calls[0].request.content)
    assert payload["ccRecipients"] == [{"emailAddress": {"address": "chef@armosa.test"}}]
    assert payload["toRecipients"] == [{"emailAddress": {"address": ticket.recipient_email}}]


def test_recherche_annuaire_pour_la_copie(technician_client):
    DirectoryUserFactory(display_name="Paul Chef", email="paul.chef@armosa.test")
    DirectoryUserFactory(display_name="Paul Sansmail", email="")
    url = reverse("directory:search")
    content = technician_client.get(url, {"target": "cc", "cc_q": "paul"}).content.decode()
    assert 'data-cc-add="paul.chef@armosa.test"' in content
    assert "Sansmail" not in content
    # Adresse hors annuaire : proposée telle quelle.
    content = technician_client.get(
        url, {"target": "cc", "cc_q": "Presta@Exemple.fr"}
    ).content.decode()
    assert 'data-cc-add="presta@exemple.fr"' in content and "hors annuaire" in content
    # Adresse déjà dans l'annuaire : pas proposée deux fois.
    content = technician_client.get(
        url, {"target": "cc", "cc_q": "paul.chef@armosa.test"}
    ).content.decode()
    assert content.count('data-cc-add="paul.chef@armosa.test"') == 1
    content = technician_client.get(url, {"target": "cc", "cc_q": "zz"}).content.decode()
    assert "Aucun utilisateur ne correspond" in content
    assert technician_client.get(url, {"target": "cc", "cc_q": "z"}).content.strip() == b""
