"""Centre de notifications de l'en-tête (FR-084a).

Les notifications sont les tickets qui déclenchent une alerte (FR-084) : reçus par e-mail ou
par l'agent, pas saisis dans l'application ; et les arrivées et départs déclarés par les RH
(FR-096), sauf ceux que le technicien a déclarés lui-même. Chaque compte retient le dernier
ticket et le dernier dossier vus ; les suivants sont non lus, dans la limite d'une semaine (un
compte neuf ne part pas de tout l'historique).
"""

from datetime import timedelta

from django.utils import timezone

from directory.models import Account
from helpdesk.models import Ticket

CHANNELS = [Ticket.Channel.EMAIL, Ticket.Channel.AGENT]
UNREAD_WINDOW = timedelta(days=7)
LIMIT = 15


def received():
    return Ticket.objects.filter(channel__in=CHANNELS)


def declared(account):
    """Arrivées et départs déclarés par d'autres que ce compte, non annulés."""
    from onboarding.models import Movement

    return Movement.objects.filter(cancelled_at=None).exclude(created_by=account)


def unread_count(account) -> int:
    since = timezone.now() - UNREAD_WINDOW
    tickets = received().filter(pk__gt=account.notifications_seen_pk, created_at__gte=since)
    movements = declared(account).filter(pk__gt=account.onboarding_seen_pk, created_at__gte=since)
    return tickets.count() + movements.count()


def recent():
    """Les derniers tickets reçus, les plus récents d'abord."""
    return (
        received().select_related("requester", "assignee__directory_user").order_by("-pk")[:LIMIT]
    )


def recent_for(account) -> list:
    """Derniers tickets reçus et dossiers déclarés, mêlés du plus récent au plus ancien ;
    chacun porte `notif_type` (« ticket » ou « dossier ») et `is_unread` pour ce compte."""
    since = timezone.now() - UNREAD_WINDOW
    tickets = list(recent())
    for ticket in tickets:
        ticket.notif_type = "ticket"
        ticket.is_unread = ticket.pk > account.notifications_seen_pk and ticket.created_at >= since
    movements = list(
        declared(account)
        .select_related("employee", "assignee__directory_user", "created_by__directory_user")
        .order_by("-pk")[:LIMIT]
    )
    for movement in movements:
        movement.notif_type = "dossier"
        movement.is_unread = (
            movement.pk > account.onboarding_seen_pk and movement.created_at >= since
        )
    items = sorted(tickets + movements, key=lambda item: item.created_at, reverse=True)
    return items[:LIMIT]


def last_shown(items, notif_type: str) -> int:
    return max((i.pk for i in items if i.notif_type == notif_type), default=0)


def _advance(account, field: str, up_to: int, queryset) -> None:
    last = queryset.order_by("-pk").values_list("pk", flat=True).first() or 0
    up_to = min(up_to, last)
    if up_to > getattr(account, field):
        Account.objects.filter(pk=account.pk, **{f"{field}__lt": up_to}).update(**{field: up_to})
        setattr(account, field, up_to)


def mark_seen(account, up_to: int, movements_up_to: int = 0) -> None:
    """Tout ce qui précède les derniers éléments affichés est lu ; jamais de retour en arrière."""
    from onboarding.models import Movement

    _advance(account, "notifications_seen_pk", up_to, received())
    _advance(account, "onboarding_seen_pk", movements_up_to, Movement.objects.all())
