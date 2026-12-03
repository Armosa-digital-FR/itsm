"""Purge de tous les tickets en fin de période de test (FR-014f) : rien n'est envoyé."""

from io import StringIO

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.utils import timezone

from core.models import AuditEntry
from directory.models import DirectoryUser
from helpdesk.mail import outbound
from helpdesk.models import (
    Attachment,
    Category,
    EmailMessage,
    Ticket,
    TicketEvent,
    TicketNote,
    TimeEntry,
)
from helpdesk.services.tickets import add_note, add_time, link_equipment, save_files
from helpdesk.tasks import send_email
from inventory.models import Equipment, Licence
from tests.factories import (
    CategoryFactory,
    EquipmentFactory,
    LicenceFactory,
    TicketFactory,
)

pytestmark = pytest.mark.django_db


@pytest.fixture
def history(technician):
    """Deux tickets de test, avec note, pièce jointe, temps, e-mails et équipement lié."""
    tickets = [TicketFactory(category=CategoryFactory(name="Messagerie")), TicketFactory()]
    first = tickets[0]
    link_equipment(first, technician, EquipmentFactory())
    add_note(first, technician, TicketNote.Visibility.INTERNE, "Vu avec le demandeur")
    save_files(first, [SimpleUploadedFile("capture.png", b"\x89PNG", content_type="image/png")])
    add_time(first, technician, timezone.localdate(), 15)
    queued = EmailMessage.objects.create(  # réponse encore en file d'envoi
        direction=EmailMessage.Direction.SORTANT,
        kind=EmailMessage.Kind.NOTE_EXTERNE,
        processing=EmailMessage.Processing.A_ENVOYER,
        ticket=first,
        to_addresses=["camille@armosa.test"],
    )
    EmailMessage.objects.create(  # e-mail automatique ignoré, sans ticket
        direction=EmailMessage.Direction.ENTRANT,
        kind=EmailMessage.Kind.ENTRANT,
        processing=EmailMessage.Processing.IGNORE_AUTOMATIQUE,
    )
    LicenceFactory()
    stored = first.attachments.get().file
    return {"tickets": tickets, "queued": queued, "file": (stored.storage, stored.name)}


def run(*args) -> str:
    out = StringIO()
    call_command("purge_tickets", *args, stdout=out)
    return out.getvalue()


def test_apercu_sans_suppression(history):
    output = run()
    assert "Serait supprimé" in output and "tickets : 2" in output
    assert "e-mails journalisés : 2" in output and "pièces jointes : 1" in output
    assert "Rien n'a été supprimé : relancez avec --confirm." in output
    assert Ticket.objects.count() == 2 and EmailMessage.objects.count() == 2


def test_purge(history, monkeypatch, django_capture_on_commit_callbacks):
    def no_mail(*args, **kwargs):
        raise AssertionError("aucun e-mail ne doit partir")

    monkeypatch.setattr(outbound, "queue_email", no_mail)
    monkeypatch.setattr(outbound, "send", no_mail)
    last = max(t.number for t in history["tickets"])
    storage, name = history["file"]

    with django_capture_on_commit_callbacks(execute=True):
        output = run("--confirm")

    assert "Purge terminée." in output and "tickets : 2" in output
    for model in (Ticket, TicketNote, Attachment, TimeEntry, TicketEvent, EmailMessage):
        assert not model.objects.exists(), model
    assert not storage.exists(name)
    # L'envoi resté en file ne trouve plus son message : rien ne part.
    assert send_email(email_message_id=history["queued"].pk) == "introuvable"
    # Le reste est conservé.
    assert Equipment.objects.exists() and Licence.objects.exists()
    assert DirectoryUser.objects.exists() and Category.objects.filter(name="Messagerie").exists()
    entry = AuditEntry.objects.get(action="tickets.purge")
    assert entry.details["tickets"] == 2 and entry.actor is None
    # La numérotation continue : pas de collision avec une ancienne référence citée en réponse.
    assert TicketFactory().number > last


def test_base_deja_vide():
    assert "tickets : 0" in run("--confirm")
