"""Page d'accueil et tableau de bord des tickets (FR-081)."""

from datetime import timedelta

import pytest
from django.utils import timezone

from helpdesk.models import Ticket
from tests.factories import TicketFactory

pytestmark = pytest.mark.django_db


def test_anonyme_redirige_vers_la_connexion(client):
    response = client.get("/")
    assert response.status_code == 302 and response["Location"].startswith("/connexion/")


def test_sans_role_refuse(no_role_client):
    assert no_role_client.get("/").status_code == 403


def test_tableau_de_bord_tickets(technician_client, technician):
    TicketFactory(title="À prendre")
    TicketFactory(
        title="Le mien",
        assignee=technician,
        status=Ticket.Status.PRIS_EN_COMPTE,
        has_unread_reply=True,
    )
    TicketFactory(status=Ticket.Status.CREE, ack_breached=True, priority="haute")
    TicketFactory(status=Ticket.Status.RESOLU, resolved_at=timezone.now())
    response = technician_client.get("/")
    content = response.content.decode()
    data = response.context["blocks"][0]["context"]
    assert response.status_code == 200
    assert data["counts"]["a_traiter"] == 2
    assert data["counts"]["en_cours"] == 1
    assert data["counts"]["nouvelles_reponses"] == 1
    assert [label for label, *_ in data["kpis"]] == ["À traiter", "En cours", "Non affectés"]
    for removed in ("Mes tickets ouverts", "Délais dépassés", "mes groupes", "cette semaine"):
        assert removed not in content
    assert "À prendre" in content and "Le mien" in content
    assert "/tickets/?onglet=a_traiter" in content


def test_prochaines_echeances_colonnes(technician_client):
    now = timezone.now()
    late = TicketFactory(title="En retard", ack_due_at=now - timedelta(minutes=5))
    soon = TicketFactory(title="À venir", ack_due_at=now + timedelta(hours=2))
    content = technician_client.get("/").content.decode()
    block = content.split("Derniers tickets reçus à traiter")[1].split("</table>")[0]
    headers = "<th>N°</th><th>Demande</th><th>Priorité</th><th>Échéance</th><th>Créé le</th>"
    assert headers in block

    def row(ticket):
        return block.split(ticket.title)[1].split("</tr>")[0]

    local = timezone.localtime
    # Dépassé dès l'échéance passée, même avant le contrôle périodique ; l'heure reste visible.
    assert 'tag-danger">Dépassé' in row(late)
    assert f"{local(late.ack_due_at):%d/%m %H:%M}</div>" in row(late)
    assert "Dépassé" not in row(soon)
    assert f"{local(soon.ack_due_at):%d/%m %H:%M}</td>" in row(soon)
    assert f"{local(soon.created_at):%d/%m %H:%M}</td>" in row(soon)  # heure de Paris


def test_connexion_redirige_vers_l_accueil(technician_client):
    response = technician_client.get("/connexion/")
    assert response.status_code == 302 and response["Location"] == "/"


def test_derniers_tickets_recus_en_premier(technician_client):
    now = timezone.now()
    old = TicketFactory(title="Ancien", created_at=now - timedelta(days=3), ack_due_at=now)
    new = TicketFactory(title="Récent", created_at=now - timedelta(minutes=5), ack_due_at=now)
    upcoming = technician_client.get("/").context["blocks"][0]["context"]["upcoming"]
    assert [t.pk for t in upcoming] == [new.pk, old.pk]
