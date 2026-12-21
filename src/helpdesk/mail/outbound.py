"""Messagerie sortante (FR-012, FR-031, FR-034, FR-038, contracts/email.md, research R11).

Liste fermée des e-mails envoyés à un demandeur : accusé de réception, note externe, rappel,
résolution. Tout autre type est refusé. Envoi via Graph depuis la boîte support : brouillon
(pour connaître le Message-ID) puis envoi.
"""

import base64
import logging
import re
from functools import cache

from django.conf import settings
from django.contrib.staticfiles import finders
from django.db import transaction
from django.template.loader import render_to_string
from django.utils import timezone

from core.graph import GraphClient, get_client
from core.models import Settings
from directory.models import Account
from helpdesk.models import EmailMessage, Ticket, TicketNote

logger = logging.getLogger(__name__)

REQUESTER_KINDS = frozenset(
    {
        EmailMessage.Kind.ACCUSE_RECEPTION,
        EmailMessage.Kind.NOTE_EXTERNE,
        EmailMessage.Kind.RAPPEL,
        EmailMessage.Kind.RESOLUTION,
    }
)
CLOSE_LINK_KINDS = frozenset({EmailMessage.Kind.NOTE_EXTERNE, EmailMessage.Kind.RAPPEL})
INLINE_ATTACHMENT_LIMIT = 3 * 1024 * 1024  # au-delà : session d'upload Graph


class EmailNotAllowed(ValueError):
    """Type d'e-mail non autorisé vers un demandeur (FR-038)."""


@cache
def logo_bytes() -> bytes:
    path = finders.find("img/logo.png")
    with open(path, "rb") as handle:
        return handle.read()


def default_mailbox() -> str:
    mailboxes = Settings.load().support_mailboxes
    return mailboxes[0] if mailboxes else ""


def _context(**extra) -> dict:
    return {"base_url": settings.ITSM_BASE_URL, **extra}


def queue_email(
    ticket: Ticket,
    kind: str,
    note: TicketNote | None = None,
    extra: dict | None = None,
    cc=(),
) -> EmailMessage | None:
    """Prépare un e-mail au demandeur et planifie son envoi après validation.

    `cc` : personnes en copie d'une réponse (FR-014h) ; le demandeur et les boîtes support en
    sont retirés.
    """
    if kind not in REQUESTER_KINDS:
        raise EmailNotAllowed(f"Aucun e-mail « {kind} » ne peut être envoyé au demandeur.")
    if ticket.anonymized_at:
        return None
    recipient = ticket.recipient_email
    if not recipient:
        logger.info("pas de destinataire pour l'e-mail", extra={"ticket": ticket.pk, "kind": kind})
        return None
    mailbox = ticket.mailbox or default_mailbox()
    close_url = ""
    if kind in CLOSE_LINK_KINDS and ticket.status in Ticket.OPEN_STATUSES:
        from helpdesk.services.closure import close_url as make_close_url

        close_url = make_close_url(ticket)  # bouton « Ma demande est résolue » (FR-033a)
    context = _context(
        close_url=close_url,
        ticket=ticket,
        note=note,
        extra=extra or {},
        note_html=email_html(note.body_html) if note is not None and note.body_html else "",
        resolution_html=(
            email_html(ticket.resolution_html)
            if kind == EmailMessage.Kind.RESOLUTION and ticket.resolution_html
            else ""
        ),
    )
    message = EmailMessage.objects.create(
        direction=EmailMessage.Direction.SORTANT,
        kind=kind,
        processing=EmailMessage.Processing.A_ENVOYER,
        ticket=ticket,
        mailbox=mailbox,
        subject=f"[{ticket.reference}] {ticket.title}"[:998],
        from_address=mailbox,
        to_addresses=[recipient],
        cc_addresses=copy_addresses(cc, recipient),
        body_html=render_to_string(f"email/{kind}.html", context),
        body_text=render_to_string(f"email/{kind}.txt", context),
    )
    if note is not None:
        note.email_message = message
        note.save(update_fields=["email_message"])
    _schedule(message)
    return message


def copy_addresses(cc, recipient: str) -> list[str]:
    excluded = {recipient.lower(), *(m.lower() for m in Settings.load().support_mailboxes)}
    result = []
    for address in cc:
        address = address.strip().lower()
        if address and address not in excluded and address not in result:
            result.append(address)
    return result


def inline_content_id(attachment) -> str:
    return f"att-{attachment.pk}"


def email_html(html: str) -> str:
    """HTML d'une note pour l'e-mail : images intégrées en cid:, largeur bornée."""
    from helpdesk.mail.parsing import sanitize_html

    clean = sanitize_html(html)
    clean = re.sub(r'src="/attachments/(\d+)/"', r'src="cid:att-\1"', clean)
    return clean.replace(
        "<img ", '<img style="display:block;max-width:100%;height:auto;margin:8px 0;" '
    )


def send_technician_alert(
    recipients: list[str],
    subject: str,
    body: str,
    ticket: Ticket | None = None,
    link: tuple[str, str] | None = None,
) -> EmailMessage | None:
    """Alerte aux techniciens ou administrateurs (jamais au demandeur).

    `link` : (libellé, chemin) d'une page de l'ITSM autre qu'un ticket, ex. un dossier
    d'arrivée ou de départ."""
    recipients = sorted({r for r in recipients if r})
    if not recipients:
        logger.warning("alerte sans destinataire", extra={"subject": subject})
        return None
    mailbox = (ticket.mailbox if ticket else "") or default_mailbox()
    context = _context(ticket=ticket, subject=subject, body=body)
    if link:
        context["link"] = {"label": link[0], "url": settings.ITSM_BASE_URL.rstrip("/") + link[1]}
    message = EmailMessage.objects.create(
        direction=EmailMessage.Direction.SORTANT,
        kind=EmailMessage.Kind.ALERTE_TECHNICIEN,
        processing=EmailMessage.Processing.A_ENVOYER,
        ticket=ticket,
        mailbox=mailbox,
        subject=f"[ITSM] {subject}"[:998],
        from_address=mailbox,
        to_addresses=recipients,
        body_html=render_to_string("email/alerte.html", context),
        body_text=render_to_string("email/alerte.txt", context),
    )
    _schedule(message)
    return message


def admin_emails() -> list[str]:
    return [
        account.email
        for account in Account.objects.filter(
            is_active=True, roles__contains=[Account.ROLE_ADMIN]
        ).select_related("directory_user")
        if account.email
    ]


def send_admin_alert(subject: str, body: str) -> None:
    send_technician_alert(admin_emails(), subject, body)


def _schedule(message: EmailMessage) -> None:
    def defer():
        from helpdesk.tasks import send_email

        send_email.defer(email_message_id=message.pk)

    transaction.on_commit(defer)


def _file_attachment(name: str, content_type: str, data: bytes, **extra) -> dict:
    return {
        "@odata.type": "#microsoft.graph.fileAttachment",
        "name": name,
        "contentType": content_type or "application/octet-stream",
        "contentBytes": base64.b64encode(data).decode(),
        **extra,
    }


def send(message: EmailMessage, client: GraphClient | None = None) -> EmailMessage:
    """Envoie un e-mail préparé. Lève une exception en cas d'échec (reprise par la tâche)."""
    if message.processing in (EmailMessage.Processing.ENVOYE, EmailMessage.Processing.SIMULE):
        return message
    if not settings.ITSM_GRAPH_ENABLED:
        message.processing = EmailMessage.Processing.SIMULE
        message.sent_at = timezone.now()
        message.save(update_fields=["processing", "sent_at"])
        return message
    try:
        if not message.mailbox:
            raise ValueError("Aucune boîte support n'est paramétrée pour l'envoi.")
        client = client or get_client()
        base = f"/users/{message.mailbox}/messages"
        inline, large = (
            [
                _file_attachment(
                    "logo.png", "image/png", logo_bytes(), isInline=True, contentId="logo"
                )
            ],
            [],
        )
        attachments = [a for note in message.notes.all() for a in note.attachments.all()]
        if message.kind == EmailMessage.Kind.RESOLUTION and message.ticket_id:
            # Images de la résolution (FR-032a) : seulement celles que le corps affiche.
            attachments += [
                a
                for a in message.ticket.attachments.filter(in_resolution=True)
                if f'cid:{inline_content_id(a)}"' in message.body_html
            ]
        for attachment in attachments:
            # Images insérées dans le texte (FR-014c) : jointes « inline » et référencées
            # par cid:att-<id> dans le corps.
            embedded = {}
            if f'cid:{inline_content_id(attachment)}"' in message.body_html:
                embedded = {"isInline": True, "contentId": inline_content_id(attachment)}
            if attachment.size <= INLINE_ATTACHMENT_LIMIT:
                with attachment.file.open("rb") as handle:
                    inline.append(
                        _file_attachment(
                            attachment.filename,
                            attachment.content_type,
                            handle.read(),
                            **embedded,
                        )
                    )
            else:
                large.append((attachment, embedded))
        draft = client.post(
            base,
            json={
                "subject": message.subject,
                "body": {"contentType": "HTML", "content": message.body_html},
                "toRecipients": [{"emailAddress": {"address": a}} for a in message.to_addresses],
                "ccRecipients": [{"emailAddress": {"address": a}} for a in message.cc_addresses],
                "attachments": inline,
            },
        )
        message.graph_id = draft["id"]
        message.internet_message_id = draft.get("internetMessageId") or None
        message.conversation_id = draft.get("conversationId", "")
        message.save(update_fields=["graph_id", "internet_message_id", "conversation_id"])
        for attachment, embedded in large:
            session = client.post(
                f"{base}/{message.graph_id}/attachments/createUploadSession",
                json={
                    "AttachmentItem": {
                        "attachmentType": "file",
                        "name": attachment.filename,
                        "size": attachment.size,
                        "contentType": attachment.content_type or "application/octet-stream",
                        **embedded,
                    }
                },
            )
            with attachment.file.open("rb") as handle:
                client.upload_large_file(session["uploadUrl"], handle.read())
        client.post(f"{base}/{message.graph_id}/send")
    except Exception as exc:
        message.processing = EmailMessage.Processing.ECHEC
        message.error = f"{type(exc).__name__}: {exc}"[:2000]
        message.save(update_fields=["processing", "error"])
        raise
    message.processing = EmailMessage.Processing.ENVOYE
    message.sent_at = timezone.now()
    message.error = ""
    message.save(update_fields=["processing", "sent_at", "error"])
    return message
