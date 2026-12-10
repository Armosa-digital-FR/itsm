"""Clôture d'un ticket par son demandeur, depuis un lien des e-mails du support (FR-033a).

Le lien est signé (aucun compte requis) et mène à une page de confirmation : seule la
validation du formulaire clôture le ticket, pas l'ouverture du lien (les antivirus de
messagerie ouvrent les liens des e-mails pour les analyser).
"""

from django.conf import settings
from django.core import signing
from django.db import transaction
from django.urls import reverse

from helpdesk.mail.outbound import send_technician_alert
from helpdesk.models import Ticket, TicketEvent, TicketNote
from helpdesk.services.lifecycle import change_status, record_event

SALT = "helpdesk.requester-close"
MAX_AGE = 180 * 24 * 3600  # un lien reste valable six mois
DEFAULT_RESOLUTION = "Demande résolue, confirmée par le demandeur."

S = Ticket.Status


def close_url(ticket: Ticket) -> str:
    token = signing.dumps(ticket.pk, salt=SALT)
    return settings.ITSM_BASE_URL.rstrip("/") + reverse("helpdesk:requester_close", args=[token])


def ticket_from_token(token: str) -> Ticket | None:
    try:
        pk = signing.loads(token, salt=SALT, max_age=MAX_AGE)
    except signing.BadSignature:  # comprend SignatureExpired
        return None
    return Ticket.objects.filter(pk=pk, anonymized_at__isnull=True).first()


def can_close(ticket: Ticket) -> bool:
    return ticket.status in Ticket.OPEN_STATUSES or ticket.status == S.RESOLU


def _last_reply(ticket: Ticket) -> TicketNote | None:
    return (
        ticket.notes.filter(direction=TicketNote.Direction.SORTANT).order_by("-created_at").first()
    )


@transaction.atomic
def close_by_requester(ticket: Ticket) -> bool:
    """Ferme le ticket à la demande du demandeur ; faux s'il était déjà fermé.

    Ticket ouvert : résolu (résolution = dernière réponse du support, sans e-mail de
    résolution) puis fermé aussitôt, sans délai de contestation. Ticket déjà résolu : fermé.
    Le technicien affecté est prévenu par e-mail.
    """
    ticket = Ticket.objects.select_for_update().get(pk=ticket.pk)
    if not can_close(ticket):
        return False
    if ticket.status != S.RESOLU:
        reply = _last_reply(ticket)
        change_status(
            ticket,
            S.RESOLU,
            resolution=(reply.body_text.strip() if reply else "") or DEFAULT_RESOLUTION,
            resolution_html=reply.body_html if reply and reply.body_text.strip() else "",
            resolution_kind=Ticket.ResolutionKind.DEMANDEUR,
            notify=False,
        )
    change_status(ticket, S.FERME)
    who = str(ticket.requester) if ticket.requester_id else ticket.requester_email
    record_event(ticket, TicketEvent.Kind.CLOTURE_DEMANDEUR, None, "", who)
    assignee = ticket.assignee
    if assignee is not None and assignee.is_active and assignee.email:
        send_technician_alert(
            [assignee.email],
            f"{ticket.reference} clôturé par le demandeur : {ticket.title}",
            f"{who} a confirmé que sa demande est résolue. Le ticket est fermé.",
            ticket=ticket,
        )
    return True
