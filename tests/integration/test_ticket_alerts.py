"""Alertes de nouveaux tickets : son et notification système (FR-084)."""

import pytest
from django.urls import reverse

from helpdesk.models import Ticket
from tests.factories import TicketFactory

pytestmark = pytest.mark.django_db

URL = reverse("helpdesk:ticket_alerts")


def test_sans_curseur_donne_le_point_de_depart(technician_client):
    ticket = TicketFactory()
    data = technician_client.get(URL).json()
    assert data == {
        "last": ticket.pk,
        "dossiers_last": 0,
        "count": 0,
        "tickets": [],
        "dossiers": [],
        "unread": 1,
    }


def test_base_vide(technician_client):
    assert technician_client.get(URL).json()["last"] == 0
    assert technician_client.get(URL, {"apres": "abc"}).json()["tickets"] == []


def test_nouveaux_tickets_par_mail_et_agent(technician_client):
    before = TicketFactory()
    mail = TicketFactory(title="Imprimante en panne", channel=Ticket.Channel.EMAIL)
    TicketFactory(title="Saisi à la main", channel=Ticket.Channel.APP)
    agent = TicketFactory(
        title="VPN",
        channel=Ticket.Channel.AGENT,
        requester=None,
        requester_email="jeanne@armosa.test",
    )
    data = technician_client.get(URL, {"apres": before.pk}).json()
    assert data["last"] == agent.pk
    assert data["count"] == 2
    assert data["tickets"] == [
        {
            "reference": mail.reference,
            "title": "Imprimante en panne",
            "requester": str(mail.requester),
            "url": reverse("helpdesk:ticket_detail", args=[mail.number]),
        },
        {
            "reference": agent.reference,
            "title": "VPN",
            "requester": "jeanne@armosa.test",
            "url": reverse("helpdesk:ticket_detail", args=[agent.number]),
        },
    ]
    assert technician_client.get(URL, {"apres": agent.pk}).json()["tickets"] == []


def test_au_dela_de_trois_le_total_est_donne(technician_client):
    before = TicketFactory()
    TicketFactory.create_batch(5)
    data = technician_client.get(URL, {"apres": before.pk}).json()
    assert data["count"] == 5 and len(data["tickets"]) == 3
    assert data["list_url"] == reverse("helpdesk:ticket_list") + "?onglet=a_traiter"


def test_anonyme_redirige(client):
    assert client.get(URL).status_code == 302


def test_sans_role_refuse(no_role_client):
    assert no_role_client.get(URL).status_code == 403


def test_bouton_dans_l_en_tete(technician_client):
    content = technician_client.get(reverse("helpdesk:ticket_list")).content.decode()
    assert f'data-alerts-url="{URL}"' in content
    assert "Notifications" in content and 'aria-controls="notif-panel"' in content
