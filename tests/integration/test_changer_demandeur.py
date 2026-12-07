"""Changer le demandeur d'un ticket, notamment après un transfert (FR-014i)."""

import pytest
from django.urls import reverse

from helpdesk.models import EmailMessage, Ticket, TicketEvent
from helpdesk.services import tickets as svc
from tests.factories import DirectoryUserFactory, TicketFactory

pytestmark = pytest.mark.django_db
K = EmailMessage.Kind


def url(ticket):
    return reverse("helpdesk:ticket_requester", args=[ticket.number])


def detail(client, ticket):
    return client.get(reverse("helpdesk:ticket_detail", args=[ticket.number]))


def acks(ticket):
    return ticket.emails.filter(kind=K.ACCUSE_RECEPTION)


def test_changer_le_demandeur(technician_client):
    ticket = TicketFactory()
    eden = DirectoryUserFactory(display_name="Eden Laurent", email="eden@armosa.test")
    response = technician_client.post(url(ticket), {"requester": eden.pk, "acknowledge": "on"})
    assert response.status_code == 302
    ticket.refresh_from_db()
    assert ticket.requester == eden and ticket.requester_email == "eden@armosa.test"
    assert (ticket.subsidiary, ticket.site) == (eden.subsidiary, eden.site)
    assert ticket.recipient_email == "eden@armosa.test"  # les réponses vont au nouveau demandeur
    assert acks(ticket).get().to_addresses == ["eden@armosa.test"]
    kinds = set(ticket.events.values_list("kind", flat=True))
    assert {TicketEvent.Kind.DEMANDEUR, TicketEvent.Kind.FILIALE, TicketEvent.Kind.SITE} <= kinds
    page = technician_client.get(reverse("helpdesk:ticket_detail", args=[ticket.number]))
    assert "Eden Laurent" in page.content.decode()


def test_sans_accuse_de_reception(technician_client):
    ticket = TicketFactory()
    technician_client.post(url(ticket), {"requester": DirectoryUserFactory().pk})
    assert not acks(ticket).exists()


def test_pas_d_accuse_pour_un_ticket_resolu(technician):
    ticket = TicketFactory(status=Ticket.Status.RESOLU)
    assert svc.change_requester(ticket, technician, DirectoryUserFactory(), acknowledge=True)
    assert not acks(ticket).exists()


def test_meme_demandeur_rien_ne_change(technician_client):
    ticket = TicketFactory()
    response = technician_client.post(
        url(ticket), {"requester": ticket.requester.pk, "acknowledge": "on"}, follow=True
    )
    assert response.status_code == 200
    assert not ticket.events.filter(kind=TicketEvent.Kind.DEMANDEUR).exists()


def test_entite_conservee_si_le_nouveau_demandeur_n_en_a_pas(technician):
    ticket = TicketFactory()
    before = ticket.subsidiary
    svc.change_requester(ticket, technician, DirectoryUserFactory(subsidiary=None, site=None))
    ticket.refresh_from_db()
    assert ticket.subsidiary == before


def test_choix_obligatoire(technician_client):
    ticket = TicketFactory()
    response = technician_client.post(url(ticket), {"acknowledge": "on"})
    assert response.status_code == 422
    assert "Choisissez le nouveau demandeur." in response.content.decode()


def forwarded(subject, body):
    forwarder = DirectoryUserFactory()  # le collègue qui transfère à la boîte support
    ticket = TicketFactory(requester=forwarder, description=body, title="Accès Compta")
    EmailMessage.objects.create(
        direction=EmailMessage.Direction.ENTRANT,
        kind=K.ENTRANT,
        processing=EmailMessage.Processing.TICKET_CREE,
        ticket=ticket,
        subject=subject,
        from_address=forwarder.email,
    )
    return ticket


BODY = """Pour info, je vous transfère.

________________________________
De : {sender}
Envoyé : lundi 7 décembre 2026 10:42
Objet : Plus d'accès au dossier Compta
"""


def test_transfert_propose_le_demandeur_d_origine(technician_client):
    eden = DirectoryUserFactory(display_name="Eden Laurent", email="eden.laurent@armosa.test")
    ticket = forwarded(
        "TR: Accès Compta", BODY.format(sender="Eden Laurent <Eden.Laurent@armosa.test>")
    )
    assert svc.forwarded_requester(ticket) == eden
    content = detail(technician_client, ticket).content.decode()
    assert "demandeur d'origine <strong>Eden Laurent</strong>" in content
    assert f'name="requester" value="{eden.pk}"' in content
    svc.change_requester(ticket, None, eden)
    assert svc.forwarded_requester(ticket) is None  # déjà le demandeur


def test_transfert_outlook_sans_adresse_par_nom(technician_client):
    eden = DirectoryUserFactory(display_name="Eden Laurent")
    ticket = forwarded("Fwd: Accès Compta", BODY.format(sender="Eden Laurent"))
    assert svc.forwarded_requester(ticket) == eden
    DirectoryUserFactory(display_name="Eden Laurent")  # homonyme : on ne devine pas
    assert svc.forwarded_requester(ticket) is None


def test_pas_de_proposition_hors_transfert():
    DirectoryUserFactory(display_name="Eden Laurent", email="eden@armosa.test")
    body = BODY.format(sender="Eden Laurent <eden@armosa.test>")
    assert svc.forwarded_requester(forwarded("RE: Accès Compta", body)) is None
    assert svc.forwarded_requester(forwarded("TR: Accès", "Pas d'en-tête ici.")) is None
    assert (
        svc.forwarded_requester(forwarded("TR: Accès", BODY.format(sender="x@inconnu.fr"))) is None
    )
    app = TicketFactory(channel=Ticket.Channel.APP, description=body)
    assert svc.forwarded_requester(app) is None
