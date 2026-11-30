"""Suppression définitive d'un ticket, sans trace (FR-014e)."""

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse
from django.utils import timezone

from core.models import AuditEntry
from helpdesk.models import (
    Attachment,
    EmailMessage,
    Mention,
    Ticket,
    TicketEvent,
    TicketNote,
    TimeEntry,
)
from helpdesk.services.tickets import add_note, add_time, link_equipment, save_files
from tests.factories import AccountFactory, DirectoryUserFactory, EquipmentFactory, TicketFactory

pytestmark = pytest.mark.django_db


def test_suppression_complete(technician_client, technician, django_capture_on_commit_callbacks):
    ivan = AccountFactory(
        directory_user=DirectoryUserFactory(given_name="Ivan", display_name="Ivan Martin")
    )
    ticket = TicketFactory(title="Doublon")
    follow_up = TicketFactory(related_ticket=ticket)
    laptop = EquipmentFactory(name="PC portable")
    link_equipment(ticket, technician, laptop)
    add_note(ticket, technician, TicketNote.Visibility.INTERNE, "@ivan doublon ?")
    save_files(ticket, [SimpleUploadedFile("capture.png", b"\x89PNG", content_type="image/png")])
    add_time(ticket, technician, timezone.localdate(), 15)
    stored = ticket.attachments.get().file
    storage, name = stored.storage, stored.name
    assert storage.exists(name) and Mention.objects.filter(account=ivan).exists()
    audit_before = AuditEntry.objects.count()

    detail = technician_client.get(reverse("helpdesk:ticket_detail", args=[ticket.number]))
    assert "Supprimer définitivement" in detail.content.decode()

    with django_capture_on_commit_callbacks(execute=True):
        response = technician_client.post(
            reverse("helpdesk:ticket_delete", args=[ticket.number]), follow=True
        )
    assert response.redirect_chain[-1][0] == reverse("helpdesk:ticket_list")
    assert f"Ticket {ticket.reference} supprimé définitivement." in response.content.decode()

    assert not Ticket.objects.filter(pk=ticket.pk).exists()
    for model in (TicketNote, Attachment, TimeEntry, TicketEvent, EmailMessage):
        assert not model.objects.filter(ticket_id=ticket.pk).exists(), model
    assert not Mention.objects.exists()
    assert not storage.exists(name)  # fichier effacé du stockage
    assert AuditEntry.objects.count() == audit_before  # aucune trace
    laptop.refresh_from_db()  # l'équipement reste, délié
    assert not laptop.tickets.exists()
    follow_up.refresh_from_db()
    assert follow_up.related_ticket is None
    assert (
        technician_client.get(reverse("helpdesk:ticket_detail", args=[ticket.number])).status_code
        == 404
    )


def test_suppression_en_post_seulement(technician_client):
    ticket = TicketFactory()
    response = technician_client.get(reverse("helpdesk:ticket_delete", args=[ticket.number]))
    assert response.status_code == 405 and Ticket.objects.filter(pk=ticket.pk).exists()
