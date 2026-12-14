"""Centre de notifications de l'en-tête (FR-084a).

Les notifications sont les tickets qui déclenchent une alerte (FR-084) : reçus par e-mail ou
par l'agent, pas saisis dans l'application. Chaque compte retient le dernier ticket vu ; les
suivants sont non lus, dans la limite d'une semaine (un compte neuf ne part pas de tout
l'historique).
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


def unread_count(account) -> int:
    return (
        received()
        .filter(
            pk__gt=account.notifications_seen_pk,
            created_at__gte=timezone.now() - UNREAD_WINDOW,
        )
        .count()
    )


def recent():
    """Les derniers tickets reçus, les plus récents d'abord."""
    return (
        received().select_related("requester", "assignee__directory_user").order_by("-pk")[:LIMIT]
    )


def recent_for(account) -> list[Ticket]:
    """`recent()`, chaque ticket portant `is_unread` pour ce compte."""
    since = timezone.now() - UNREAD_WINDOW
    items = list(recent())
    for ticket in items:
        ticket.is_unread = ticket.pk > account.notifications_seen_pk and ticket.created_at >= since
    return items


def mark_seen(account, up_to: int) -> None:
    """Tout ce qui précède `up_to` (dernier ticket affiché) est lu ; jamais de retour en arrière."""
    last = received().order_by("-pk").values_list("pk", flat=True).first() or 0
    up_to = min(up_to, last)
    if up_to > account.notifications_seen_pk:
        Account.objects.filter(pk=account.pk, notifications_seen_pk__lt=up_to).update(
            notifications_seen_pk=up_to
        )
        account.notifications_seen_pk = up_to
