"""Affectation automatique selon les compétences (US2, FR-021 à FR-023, data-model.md).

Exécutée quand l'outil d'un ticket est renseigné ou modifié, si le ticket est « créé » et
qu'il n'a pas été réaffecté à la main :

1. C = techniciens actifs compétents sur l'outil ;
2. |C| = 1 → ce technicien ;
3. sinon, si l'outil a un groupe compétent → ce groupe ;
4. sinon, si |C| ≥ 2 → le moins chargé (tickets ouverts), puis le moins récemment affecté ;
5. sinon → aucune affectation (file de dispatch).
"""

from datetime import UTC, datetime

from django.db.models import BigIntegerField, Count, Max, OuterRef, Q, Subquery, Value
from django.db.models.fields.json import KT
from django.db.models.functions import Cast, Coalesce
from django.dispatch import receiver

from directory.models import Account
from helpdesk.mail.outbound import send_technician_alert
from helpdesk.models import Ticket, TicketEvent, Tool
from helpdesk.services.lifecycle import record_event
from helpdesk.signals import ticket_qualified

EPOCH = datetime(1970, 1, 1, tzinfo=UTC)


def competent_technicians(tool: Tool):
    return Account.objects.filter(is_active=True, skills__tool=tool).exclude(roles=[]).distinct()


def pick_least_loaded(candidates):
    """Moins de tickets ouverts, puis affecté le moins récemment, puis identifiant."""
    last_assigned = (
        TicketEvent.objects.filter(kind=TicketEvent.Kind.AFFECTATION)
        .annotate(assignee_pk=Cast(KT("data__assignee"), BigIntegerField()))
        .filter(assignee_pk=OuterRef("pk"))
        .order_by()
        .values("assignee_pk")
        .annotate(last=Max("at"))
        .values("last")
    )
    return (
        candidates.annotate(
            open_tickets=Count(
                "assigned_tickets",
                filter=Q(assigned_tickets__status__in=Ticket.OPEN_STATUSES),
                distinct=True,
            ),
            last_assigned=Coalesce(Subquery(last_assigned), Value(EPOCH)),
        )
        .order_by("open_tickets", "last_assigned", "pk")
        .first()
    )


def _label(ticket: Ticket) -> str:
    parts = []
    if ticket.assignee_id:
        parts.append(ticket.assignee.display_name)
    if ticket.assigned_group_id:
        parts.append(f"groupe {ticket.assigned_group.name}")
    return " · ".join(parts)


EXCERPT_CHARS = 300


def _summary(ticket: Ticket) -> str:
    requester = str(ticket.requester or ticket.requester_email or "demandeur inconnu")
    if ticket.subsidiary_id:
        requester += f" ({ticket.subsidiary})"
    lines = [
        f"{ticket.reference} · {ticket.title}",
        f"Demandeur : {requester}",
        f"Priorité : {ticket.get_priority_display()} · Statut : {ticket.get_status_display()}",
    ]
    excerpt = (ticket.description or "").strip()
    if excerpt:
        if len(excerpt) > EXCERPT_CHARS:
            excerpt = excerpt[:EXCERPT_CHARS].rstrip() + "…"
        lines += ["", excerpt]
    return "\n".join(lines)


def notify_assignee(ticket: Ticket, actor=None, previous_assignee_id=None) -> bool:
    """E-mail au technicien à qui un ticket ouvert vient d'être affecté (FR-024a).

    Rien si le technicien s'est affecté lui-même, s'il l'était déjà, ou s'il n'a pas d'e-mail.
    """
    assignee = ticket.assignee
    if assignee is None or assignee.pk == previous_assignee_id:
        return False
    if actor is not None and actor.pk == assignee.pk:
        return False
    if ticket.status not in Ticket.OPEN_STATUSES or not assignee.is_active or not assignee.email:
        return False
    by = (
        f"Affecté par {actor.display_name}."
        if actor is not None
        else f"Affectation automatique (compétence sur l'outil {ticket.tool})."
        if ticket.tool_id
        else "Affectation automatique."
    )
    send_technician_alert(
        [assignee.email],
        f"{ticket.reference} vous est affecté : {ticket.title}",
        f"{by}\n\n{_summary(ticket)}",
        ticket=ticket,
    )
    return True


def notify_bulk(assignee, actor, tickets: list[Ticket]) -> bool:
    """Réaffectation en masse : un seul e-mail récapitulatif au nouveau technicien."""
    if not tickets or assignee is None or not assignee.is_active or not assignee.email:
        return False
    if actor is not None and actor.pk == assignee.pk:
        return False
    if len(tickets) == 1:
        return notify_assignee(tickets[0], actor)
    by = f"Réaffectés par {actor.display_name}." if actor else "Réaffectés par l'ITSM."
    lines = [f"- {t.reference} · {t.title}" for t in tickets]
    send_technician_alert(
        [assignee.email],
        f"{len(tickets)} tickets vous sont affectés",
        by + "\n\n" + "\n".join(lines),
    )
    return True


def auto_assign(ticket: Ticket, actor=None) -> bool:
    """Applique la règle ; renvoie vrai si l'affectation a changé.

    `actor` : le technicien dont la qualification a déclenché la règle (pas d'e-mail s'il
    se retrouve lui-même affecté).
    """
    if ticket.status != Ticket.Status.CREE:
        return False
    if ticket.assignment_mode == Ticket.AssignmentMode.MANUEL:
        return False

    assignee = group = None
    if ticket.tool_id:
        candidates = competent_technicians(ticket.tool)
        count = candidates.count()
        if count == 1:
            assignee = candidates.first()
        elif ticket.tool.default_group_id:
            group = ticket.tool.default_group
        elif count >= 2:
            assignee = pick_least_loaded(candidates)

    previous_auto = ticket.assignment_mode == Ticket.AssignmentMode.AUTO
    if assignee is None and group is None and not previous_auto:
        return False  # étape 5 : rien à défaire, le ticket reste dans la file de dispatch
    if (ticket.assignee_id, ticket.assigned_group_id) == (
        getattr(assignee, "pk", None),
        getattr(group, "pk", None),
    ):
        return False

    old = _label(ticket)
    previous = ticket.assignee_id
    ticket.assignee, ticket.assigned_group = assignee, group
    ticket.assignment_mode = (
        Ticket.AssignmentMode.AUTO if (assignee or group) else Ticket.AssignmentMode.AUCUN
    )
    ticket.save(update_fields=["assignee", "assigned_group", "assignment_mode", "updated_at"])
    record_event(
        ticket,
        TicketEvent.Kind.AFFECTATION,
        None,
        old,
        _label(ticket) or "file de dispatch",
        mode="auto",
        assignee=getattr(assignee, "pk", None),
        group=getattr(group, "pk", None),
        tool=ticket.tool_id,
    )
    notify_assignee(ticket, actor, previous)
    return True


@receiver(ticket_qualified, dispatch_uid="helpdesk_auto_assign")
def on_ticket_qualified(sender, ticket, actor=None, changed=(), **kwargs):
    if "tool" in changed:
        auto_assign(ticket, actor)
