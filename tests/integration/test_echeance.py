"""Modifier l'échéance de prise en compte d'un ticket (FR-037a)."""

from datetime import timedelta

import pytest
from django.urls import reverse
from django.utils import timezone

from helpdesk.models import Ticket, TicketEvent
from helpdesk.services import sla
from tests.factories import TicketFactory

pytestmark = pytest.mark.django_db


def url(ticket):
    return reverse("helpdesk:ticket_deadline", args=[ticket.number])


def local_input(value):
    return f"{timezone.localtime(value):%Y-%m-%dT%H:%M}"


def test_repousser_une_echeance_depassee(technician_client, technician):
    now = timezone.now().replace(second=0, microsecond=0)
    ticket = TicketFactory(
        ack_due_at=now - timedelta(hours=1), ack_breached=True, breach_alerted_at=now
    )
    new = now + timedelta(days=2)
    response = technician_client.post(url(ticket), {"ack_due_at": local_input(new)})
    assert response.status_code == 302
    ticket.refresh_from_db()
    assert ticket.ack_due_at == new
    assert not ticket.ack_breached and ticket.breach_alerted_at is None  # alerte réarmée
    event = ticket.events.get(kind=TicketEvent.Kind.ECHEANCE)
    assert event.actor == technician
    assert event.new_value == f"{timezone.localtime(new):%d/%m/%Y %H:%M}"
    page = technician_client.get(reverse("helpdesk:ticket_detail", args=[ticket.number]))
    content = page.content.decode()
    assert "Modifier l'échéance" in content and local_input(new) in content
    assert f"{timezone.localtime(new):%d/%m/%Y %H:%M}" in content


def test_echeance_passee_avant_prise_en_compte_est_depassee(technician):
    now = timezone.now()
    ticket = TicketFactory(ack_due_at=now + timedelta(hours=4))
    assert sla.set_ack_due(ticket, technician, now - timedelta(minutes=1))
    assert ticket.ack_breached and ticket.breach_alerted_at is None
    assert sla.check_ack_deadlines() == 1  # l'alerte part au prochain contrôle


def test_apres_prise_en_compte_le_depassement_est_recalcule(technician):
    now = timezone.now()
    ticket = TicketFactory(
        status=Ticket.Status.PRIS_EN_COMPTE,
        acknowledged_at=now - timedelta(hours=1),
        ack_due_at=now - timedelta(hours=2),
        ack_breached=True,
    )
    sla.set_ack_due(ticket, technician, now)
    assert not ticket.ack_breached  # pris en compte avant la nouvelle échéance
    sla.set_ack_due(ticket, technician, now - timedelta(hours=3))
    assert ticket.ack_breached


def test_meme_valeur_rien_ne_change(technician):
    due = timezone.now().replace(second=0, microsecond=0)
    ticket = TicketFactory(ack_due_at=due)
    assert not sla.set_ack_due(ticket, technician, due)
    assert not ticket.events.filter(kind=TicketEvent.Kind.ECHEANCE).exists()


def test_date_invalide(technician_client):
    ticket = TicketFactory(ack_due_at=timezone.now())
    response = technician_client.post(url(ticket), {"ack_due_at": "demain"})
    assert response.status_code == 422
    assert "Date et heure invalides." in response.content.decode()
    response = technician_client.post(url(ticket), {})
    assert "Indiquez la nouvelle échéance." in response.content.decode()


def test_pas_de_modification_sur_un_ticket_ferme(technician_client):
    ticket = TicketFactory(status=Ticket.Status.FERME, ack_due_at=timezone.now())
    page = technician_client.get(reverse("helpdesk:ticket_detail", args=[ticket.number]))
    assert "Modifier l'échéance" not in page.content.decode()
    response = technician_client.post(url(ticket), {"ack_due_at": "2027-01-04T09:00"})
    assert response.status_code == 422
    assert not ticket.events.filter(kind=TicketEvent.Kind.ECHEANCE).exists()
