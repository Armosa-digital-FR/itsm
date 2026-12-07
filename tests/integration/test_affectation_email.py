"""E-mail au technicien à qui un ticket est affecté (FR-024a)."""

import pytest
from django.urls import reverse

from helpdesk.models import EmailMessage, Skill, Ticket
from helpdesk.services import tickets as svc
from helpdesk.services.assignment import auto_assign
from tests.factories import AccountFactory, DirectoryUserFactory, TicketFactory, ToolFactory

pytestmark = pytest.mark.django_db


def alerts():
    return EmailMessage.objects.filter(kind=EmailMessage.Kind.ALERTE_TECHNICIEN)


@pytest.fixture
def zoe():
    return AccountFactory(
        directory_user=DirectoryUserFactory(display_name="Zoé Bonnet", email="zoe@armosa.test")
    )


def test_affectation_manuelle_previent_le_technicien(technician_client, technician, zoe):
    ticket = TicketFactory(
        title="Imprimante en panne",
        description="Le bac 2 est bloqué.",
        requester=DirectoryUserFactory(display_name="Camille Martin"),
    )
    technician_client.post(
        reverse("helpdesk:ticket_assign", args=[ticket.number]), {"assignee": zoe.pk}
    )
    message = alerts().get()
    assert message.to_addresses == ["zoe@armosa.test"]
    assert message.subject == f"[ITSM] {ticket.reference} vous est affecté : Imprimante en panne"
    assert f"Affecté par {technician.display_name}." in message.body_text
    assert "Demandeur : Camille Martin" in message.body_text
    assert "Le bac 2 est bloqué." in message.body_text
    assert f"/tickets/{ticket.number}/" in message.body_text


def test_pas_d_e_mail_quand_on_se_l_affecte_soi_meme(technician):
    ticket = TicketFactory()
    svc.assign(ticket, technician, assignee=technician)
    svc.take(TicketFactory(), technician)
    assert not alerts().exists()


def test_pas_d_e_mail_si_deja_affecte_ou_groupe_seul(technician, zoe):
    ticket = TicketFactory(assignee=zoe)
    svc.assign(ticket, technician, assignee=zoe)  # changement de groupe seulement
    svc.assign(TicketFactory(), technician, assignee=None)
    assert not alerts().exists()


def test_pas_d_e_mail_pour_un_ticket_clos_ou_sans_adresse(technician, zoe):
    svc.assign(TicketFactory(status=Ticket.Status.RESOLU), technician, assignee=zoe)
    no_mail = AccountFactory(directory_user=DirectoryUserFactory(email=""))
    svc.assign(TicketFactory(), technician, assignee=no_mail)
    assert not alerts().exists()


def test_affectation_automatique(zoe, technician):
    tool = ToolFactory(name="ERP")
    Skill.objects.create(technician=zoe, tool=tool)
    ticket = TicketFactory(tool=tool)
    assert auto_assign(ticket)
    message = alerts().get()
    assert message.to_addresses == ["zoe@armosa.test"]
    assert "Affectation automatique (compétence sur l'outil ERP)." in message.body_text
    # Le technicien qui qualifie et se retrouve lui-même affecté n'est pas prévenu.
    Skill.objects.create(technician=technician, tool=ToolFactory(name="Paie"))
    other = TicketFactory(tool=Skill.objects.get(technician=technician).tool)
    assert auto_assign(other, technician)
    assert alerts().count() == 1


def test_reaffectation_en_masse_un_seul_recapitulatif(admin_client_itsm, zoe):
    leaving = AccountFactory()
    first, second = TicketFactory(assignee=leaving), TicketFactory(assignee=leaving)
    admin_client_itsm.post(
        reverse("helpdesk:bulk_assign"), {"from_technician": leaving.pk, "assignee": zoe.pk}
    )
    message = alerts().get()
    assert message.subject == "[ITSM] 2 tickets vous sont affectés"
    assert f"- {first.reference} · {first.title}" in message.body_text
    assert f"- {second.reference} · {second.title}" in message.body_text


def test_reaffectation_en_masse_d_un_seul_ticket(technician, zoe):
    leaving = AccountFactory()
    ticket = TicketFactory(assignee=leaving)
    svc.bulk_reassign(leaving, technician, to_technician=zoe)
    assert alerts().get().subject.startswith(f"[ITSM] {ticket.reference} vous est affecté")


def test_texte_brut_sans_entites_html():
    """La partie texte des e-mails n'est pas échappée comme du HTML (« L&#x27;écran »)."""
    from helpdesk.mail.outbound import queue_email

    ticket = TicketFactory(title="L'écran reste noir")
    message = queue_email(ticket, EmailMessage.Kind.ACCUSE_RECEPTION)
    assert "L'écran reste noir" in message.body_text
    assert "&#x27;" not in message.body_text
    assert "L&#x27;écran" in message.body_html or "L'écran" in message.body_html
