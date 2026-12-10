"""Le demandeur clôture lui-même sa demande depuis les e-mails du support (FR-033a)."""

import re
from datetime import timedelta

import pytest
import time_machine
from django.urls import reverse
from django.utils import timezone

from helpdesk.models import EmailMessage, Ticket, TicketEvent, TicketNote
from helpdesk.services import closure
from helpdesk.services import tickets as svc
from helpdesk.services.reminders import send_reminders
from tests.factories import AccountFactory, DirectoryUserFactory, TicketFactory

pytestmark = pytest.mark.django_db
S = Ticket.Status
K = EmailMessage.Kind


@pytest.fixture
def zoe():
    return AccountFactory(
        directory_user=DirectoryUserFactory(display_name="Zoé Bonnet", email="zoe@armosa.test")
    )


@pytest.fixture
def ticket(zoe):
    requester = DirectoryUserFactory(display_name="Camille Martin", email="camille@armosa.test")
    return TicketFactory(
        title="Imprimante en panne", requester=requester, status=S.PRIS_EN_COMPTE, assignee=zoe
    )


def path_of(url: str) -> str:
    return url.split("localhost:8000", 1)[-1] if "localhost:8000" in url else url


def link_in(message: EmailMessage) -> str:
    match = re.search(r'href="([^"]*/demande/cloturer/[^"]+)"', message.body_html)
    assert match, "bouton absent de l'e-mail"
    assert match.group(1) in message.body_text
    return match.group(1)


def test_le_bouton_est_dans_les_reponses(ticket, zoe):
    svc.add_note(ticket, zoe, TicketNote.Visibility.EXTERNE, "Le pilote est réinstallé.")
    message = ticket.emails.get(kind=K.NOTE_EXTERNE)
    assert "Ma demande est résolue" in message.body_html
    assert closure.ticket_from_token(link_in(message).rstrip("/").rsplit("/", 1)[-1]) == ticket
    svc.add_note(ticket, zoe, TicketNote.Visibility.INTERNE, "Note interne.")
    assert ticket.emails.count() == 1  # rien pour une note interne


def test_le_bouton_est_dans_les_relances(ticket):
    ticket.status = S.ATTENTE_REPONSE
    ticket.waiting_since = timezone.now() - timedelta(days=30)
    ticket.save()
    send_reminders()
    link_in(ticket.emails.get(kind=K.RAPPEL))


def test_pas_de_bouton_dans_l_accuse_ni_la_resolution(ticket, zoe):
    from helpdesk.mail.outbound import queue_email

    ack = queue_email(ticket, K.ACCUSE_RECEPTION)
    assert "/demande/cloturer/" not in ack.body_html
    svc.change_status(ticket, S.RESOLU, zoe, resolution="Pilote réinstallé.")
    assert "/demande/cloturer/" not in ticket.emails.get(kind=K.RESOLUTION).body_html


def test_ouvrir_le_lien_ne_cloture_pas(client, ticket):
    response = client.get(path_of(closure.close_url(ticket)))
    assert response.status_code == 200
    content = response.content.decode()
    assert "Oui, ma demande est résolue" in content and "Imprimante en panne" in content
    ticket.refresh_from_db()
    assert ticket.status == S.PRIS_EN_COMPTE


def test_confirmer_ferme_le_ticket(client, ticket, zoe):
    svc.add_note(ticket, zoe, TicketNote.Visibility.EXTERNE, "Le pilote est réinstallé.")
    url = path_of(closure.close_url(ticket))
    response = client.post(url)
    assert "votre demande est clôturée" in response.content.decode()
    ticket.refresh_from_db()
    assert ticket.status == S.FERME and ticket.closed_at and ticket.resolved_at
    assert ticket.resolution_kind == Ticket.ResolutionKind.DEMANDEUR
    assert ticket.resolution == "Le pilote est réinstallé."  # la dernière réponse du support
    assert not ticket.emails.filter(kind=K.RESOLUTION).exists()  # il vient de confirmer
    event = ticket.events.get(kind=TicketEvent.Kind.CLOTURE_DEMANDEUR)
    assert event.new_value == "Camille Martin" and event.actor is None

    alert = ticket.emails.get(kind=K.ALERTE_TECHNICIEN)
    assert alert.to_addresses == ["zoe@armosa.test"]
    expected = f"[ITSM] {ticket.reference} clôturé par le demandeur : Imprimante en panne"
    assert alert.subject == expected

    again = client.post(url)  # deuxième clic : rien ne change
    assert "Demande déjà clôturée" in again.content.decode()
    assert ticket.emails.filter(kind=K.ALERTE_TECHNICIEN).count() == 1
    assert "Oui, ma demande est résolue" not in client.get(url).content.decode()


def test_sans_reponse_du_support_resolution_par_defaut(client, ticket):
    ticket.assignee = None
    ticket.status = S.CREE
    ticket.save()
    client.post(path_of(closure.close_url(ticket)))
    ticket.refresh_from_db()
    assert ticket.status == S.FERME and ticket.resolution == closure.DEFAULT_RESOLUTION
    assert not ticket.emails.filter(kind=K.ALERTE_TECHNICIEN).exists()  # personne d'affecté


def test_ticket_deja_resolu_ferme_sans_toucher_la_resolution(client, ticket, zoe):
    svc.change_status(ticket, S.RESOLU, zoe, resolution="Pilote réinstallé.")
    client.post(path_of(closure.close_url(ticket)))
    ticket.refresh_from_db()
    assert ticket.status == S.FERME
    assert ticket.resolution == "Pilote réinstallé."
    assert ticket.resolution_kind == Ticket.ResolutionKind.TECHNICIEN


def test_lien_invalide_ou_expire(client, ticket):
    url = path_of(closure.close_url(ticket))
    assert client.get(url[:-3] + "xx/").status_code == 404
    with time_machine.travel(timezone.now() + timedelta(days=181)):
        response = client.post(url)
    assert response.status_code == 404 and "Lien non valable" in response.content.decode()
    ticket.refresh_from_db()
    assert ticket.status == S.PRIS_EN_COMPTE


def test_la_fiche_indique_la_confirmation(client, ticket, technician_client):
    client.post(path_of(closure.close_url(ticket)))
    page = technician_client.get(reverse("helpdesk:ticket_detail", args=[ticket.number]))
    content = page.content.decode()
    assert "confirmée par le demandeur" in content
    assert "Clôture par le demandeur" in content
