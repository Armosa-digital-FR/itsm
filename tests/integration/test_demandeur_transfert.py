"""Demandeur d'un e-mail transféré à la boîte support : l'auteur du premier e-mail (FR-014j)."""

import itertools

import pytest
from django.urls import reverse

from core.models import Settings
from helpdesk.mail.inbound import InboundMessage, handle_message
from helpdesk.models import EmailMessage, Ticket, TicketEvent
from tests.factories import DirectoryUserFactory

pytestmark = pytest.mark.django_db

MAILBOX = "support@armosa.test"
_ids = itertools.count()


@pytest.fixture(autouse=True)
def conf():
    settings = Settings.load()
    settings.support_mailboxes = [MAILBOX]
    settings.internal_domains = ["armosa.test"]
    settings.save()


@pytest.fixture
def eden(db):
    return DirectoryUserFactory(
        display_name="Eden Laurent",
        given_name="Eden",
        surname="Laurent",
        email="eden.laurent@armosa.test",
    )


@pytest.fixture
def sacha(db):  # le collègue qui transfère à la boîte support
    return DirectoryUserFactory(display_name="Sacha Roux", email="sacha.roux@armosa.test")


def header(sender: str, subject: str = "Plus d'accès au dossier Compta") -> str:
    return (
        "________________________________\n"
        f"De : {sender}\n"
        "Envoyé : lundi 7 décembre 2026 10:42\n"
        "À : Sacha Roux <sacha.roux@armosa.test>\n"
        f"Objet : {subject}\n\n"
    )


def receive(subject: str, text: str, sender: str = "sacha.roux@armosa.test", headers=None):
    message = InboundMessage(
        internet_message_id=f"<transfert-{next(_ids)}@armosa.test>",
        subject=subject,
        from_address=sender,
        body_text=text,
        headers=headers or {},
        to_addresses=[MAILBOX],
    )
    return handle_message(message, MAILBOX).ticket


def requester_events(ticket):
    return ticket.events.filter(kind=TicketEvent.Kind.DEMANDEUR)


def test_transfert_le_demandeur_est_l_auteur_du_mail(eden, sacha, technician_client):
    text = "Pour info, je vous transfère.\n\n" + header("Eden Laurent <Eden.Laurent@armosa.test>")
    ticket = receive("TR: Accès Compta", text + "Je n'ai plus accès au dossier Compta.")
    assert ticket.requester == eden and ticket.requester_email == "eden.laurent@armosa.test"
    assert (ticket.subsidiary, ticket.site) == (eden.subsidiary, eden.site)
    ack = ticket.emails.get(kind=EmailMessage.Kind.ACCUSE_RECEPTION)
    assert ack.to_addresses == ["eden.laurent@armosa.test"]
    event = requester_events(ticket).get()
    assert (event.old_value, event.new_value) == ("Sacha Roux", "Eden Laurent")
    assert event.data == {"forwarded_by": "sacha.roux@armosa.test"}

    page = technician_client.get(reverse("helpdesk:ticket_detail", args=[ticket.number]))
    content = page.content.decode()
    assert "<dt>Transféré par</dt><dd>Sacha Roux</dd>" in content
    assert "demandeur d'origine" not in content  # rien à proposer : c'est déjà fait


def test_conversation_transferee_premier_mail(eden, sacha):
    camille = DirectoryUserFactory(display_name="Camille Martin", email="camille@armosa.test")
    text = (
        "À traiter svp.\n\n"
        + header("Camille Martin <camille@armosa.test>", "RE: Accès Compta")
        + "Je relance.\n\n"
        + header("Sacha Roux <sacha.roux@armosa.test>", "RE: Accès Compta")
        + "Je regarde.\n\n"
        + header("Eden Laurent <eden.laurent@armosa.test>")
        + "Je n'ai plus accès au dossier Compta."
    )
    ticket = receive("TR: RE: Accès Compta", text)
    assert ticket.requester == eden  # le premier e-mail, pas la dernière réponse
    assert camille != ticket.requester


def test_premier_mail_externe_on_remonte_au_premier_connu(eden, sacha):
    text = (
        header("Eden Laurent <eden.laurent@armosa.test>", "RE: Devis")
        + "Merci, je fais suivre.\n\n"
        + header("Fournisseur <contact@fournisseur.fr>", "Devis")
    )
    assert receive("Fwd: Devis", text).requester == eden


def test_nom_seul_dans_les_deux_ordres(eden, sacha):
    assert receive("TR: Accès", header("Eden Laurent")).requester == eden
    assert receive("TR: Accès", header("LAURENT Eden")).requester == eden
    DirectoryUserFactory(display_name="Eden Laurent")  # homonyme : on ne devine pas
    assert receive("TR: Accès", header("Eden Laurent")).requester == sacha


def test_pas_de_changement_hors_transfert(eden, sacha):
    ticket = receive("RE: Accès Compta", header("Eden Laurent <eden.laurent@armosa.test>"))
    assert ticket.requester == sacha and not requester_events(ticket).exists()


def test_expediteur_d_origine_inconnu(sacha):
    ticket = receive("TR: Devis", header("Fournisseur <contact@fournisseur.fr>"))
    assert ticket.requester == sacha and ticket.requester_email == "sacha.roux@armosa.test"
    assert not requester_events(ticket).exists()


def test_transfert_de_son_propre_mail(sacha):
    ticket = receive("TR: Écran", header("Sacha Roux <sacha.roux@armosa.test>"))
    assert ticket.requester == sacha and not requester_events(ticket).exists()


def test_transfert_par_un_expediteur_hors_annuaire(eden):
    ticket = receive(
        "TR: Accès",
        header("Eden Laurent <eden.laurent@armosa.test>"),
        sender="prestataire@externe.fr",
    )
    assert ticket.requester == eden
    assert requester_events(ticket).get().old_value == "prestataire@externe.fr"
    assert ticket.emails.filter(kind=EmailMessage.Kind.ACCUSE_RECEPTION).exists()


def test_canal_agent_inchange(eden, sacha):
    ticket = receive(
        "TR: Accès",
        header("Eden Laurent <eden.laurent@armosa.test>"),
        headers={"x-itsm-canal": "agent"},
    )
    assert ticket.channel == Ticket.Channel.AGENT and ticket.requester == sacha
