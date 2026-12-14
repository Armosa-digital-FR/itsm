"""Centre de notifications de l'en-tête : derniers tickets reçus, non lus (FR-084a)."""

from datetime import timedelta

import pytest
from django.urls import reverse
from django.utils import timezone

from helpdesk.models import Ticket
from helpdesk.services import notifications
from tests.factories import AccountFactory, DirectoryUserFactory, TicketFactory

pytestmark = pytest.mark.django_db

PANEL = reverse("helpdesk:notifications")
SEEN = reverse("helpdesk:notifications_seen")


def test_panneau_derniers_tickets_recus(technician_client):
    zoe = AccountFactory(directory_user=DirectoryUserFactory(display_name="Zoé Bonnet"))
    mail = TicketFactory(title="Imprimante en panne", channel=Ticket.Channel.EMAIL, assignee=zoe)
    TicketFactory(title="Saisi à la main", channel=Ticket.Channel.APP)
    agent = TicketFactory(
        title="VPN", channel=Ticket.Channel.AGENT, requester=None, requester_email="j@armosa.test"
    )
    content = technician_client.get(PANEL).content.decode()
    assert "Saisi à la main" not in content  # pas d'alerte, pas de notification
    assert content.index("VPN") < content.index("Imprimante en panne")  # récents d'abord
    assert f'data-notif-last="{agent.pk}"' in content
    assert content.count('class="is-unread"') == 2
    assert "Zoé Bonnet" in content and "Non affecté" in content
    assert "De j@armosa.test" in content and f"De {mail.requester}" in content
    assert reverse("helpdesk:ticket_detail", args=[mail.number]) in content


def test_panneau_vide(technician_client):
    assert "Aucun ticket reçu" in technician_client.get(PANEL).content.decode()


def test_ouvrir_le_panneau_marque_comme_lu(technician_client, technician):
    first = TicketFactory()
    shown = TicketFactory()
    assert notifications.unread_count(technician) == 2
    later = TicketFactory()  # arrivé entre l'affichage et le marquage : reste non lu
    response = technician_client.post(SEEN, {"jusqu_a": shown.pk})
    assert response.json() == {"unread": 1}
    technician.refresh_from_db()
    assert technician.notifications_seen_pk == shown.pk

    technician_client.post(SEEN, {"jusqu_a": first.pk})  # jamais de retour en arrière
    technician.refresh_from_db()
    assert technician.notifications_seen_pk == shown.pk

    technician_client.post(SEEN, {"jusqu_a": later.pk + 1000})  # borné au dernier ticket
    technician.refresh_from_db()
    assert technician.notifications_seen_pk == later.pk
    assert 'class="is-unread"' not in technician_client.get(PANEL).content.decode()
    assert technician_client.post(SEEN).status_code == 400


def test_lu_par_compte(technician_client, technician):
    TicketFactory()
    other = AccountFactory()
    technician_client.post(SEEN, {"jusqu_a": Ticket.objects.get().pk})
    technician.refresh_from_db()
    assert notifications.unread_count(technician) == 0
    assert notifications.unread_count(other) == 1


def test_non_lus_limites_a_une_semaine(technician):
    TicketFactory(created_at=timezone.now() - timedelta(days=8))
    TicketFactory(channel=Ticket.Channel.APP)
    TicketFactory()
    assert notifications.unread_count(technician) == 1


def test_pastille_dans_l_en_tete(technician_client, technician):
    page = technician_client.get(reverse("helpdesk:ticket_list")).content.decode()
    assert "data-notifs-count hidden" in page
    TicketFactory.create_batch(2)
    page = technician_client.get(reverse("helpdesk:ticket_list")).content.decode()
    assert '<span class="count" data-notifs-count>2</span>' in page
    assert ", 2 non lues" in page


def test_releve_donne_les_non_lus(technician_client):
    before = TicketFactory()
    TicketFactory()
    url = reverse("helpdesk:ticket_alerts")
    assert technician_client.get(url, {"apres": before.pk}).json()["unread"] == 2


def test_reserve_aux_techniciens(no_role_client):  # anonyme : test_permissions_matrix
    assert no_role_client.get(PANEL).status_code == 403
    assert no_role_client.post(SEEN, {"jusqu_a": 1}).status_code == 403
