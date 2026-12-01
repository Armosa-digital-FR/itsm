"""Licences : postes consommés, dépassements, expirations (FR-064)."""

from datetime import timedelta

from django.db.models import Count, F, Q
from django.utils import timezone

from core.models import Settings
from inventory.models import Licence


def with_usage(queryset=None):
    """Annoté de `seats_used` (utilisateurs + équipements) et `over_allocated`."""
    queryset = queryset if queryset is not None else Licence.objects.all()
    return queryset.annotate(
        users_count=Count("assigned_users", distinct=True),
        equipment_count=Count("assigned_equipment", distinct=True),
    ).annotate(seats_used=F("users_count") + F("equipment_count"))


def seats_used(licence: Licence) -> int:
    return licence.assigned_users.count() + licence.assigned_equipment.count()


def is_over_allocated(licence: Licence) -> bool:
    return seats_used(licence) > licence.seats


def expiry_limit(days: int | None = None):
    days = Settings.load().licence_expiry_warning_days if days is None else days
    return timezone.localdate() + timedelta(days=days)


def expiring_soon(days: int | None = None):
    return Licence.objects.filter(expires_at__isnull=False, expires_at__lte=expiry_limit(days))


def over_allocated():
    return with_usage().filter(seats_used__gt=F("seats"))


def licence_state(licence: Licence, limit=None) -> dict:
    """Pour l'affichage : expirée, expire bientôt, dépassement."""
    limit = limit or expiry_limit()
    used = getattr(licence, "seats_used", None)
    used = seats_used(licence) if used is None else used
    today = timezone.localdate()
    return {
        "seats_used": used,
        "over": used > licence.seats,
        "expired": bool(licence.expires_at and licence.expires_at < today),
        "expiring": bool(licence.expires_at and today <= licence.expires_at <= limit),
    }


def alerts_queryset():
    return with_usage().filter(
        Q(seats_used__gt=F("seats")) | Q(expires_at__isnull=False, expires_at__lte=expiry_limit())
    )


GUESTS = "invites"
GUESTS_LABEL = "Invités"


def holders_by_entity(licence: Licence) -> list[dict]:
    """Postes occupés par des personnes, regroupés par entité (FR-064b).

    Une personne sans entité (compte invité, prestataire…) est comptée dans « Invités », placé
    en dernier ; les entités sont triées du plus grand nombre de postes au plus petit.
    """
    rows = (
        licence.assigned_users.values("subsidiary", "subsidiary__name")
        .annotate(count=Count("pk"))
        .order_by()
    )
    groups = [
        {"key": str(row["subsidiary"]), "label": row["subsidiary__name"], "count": row["count"]}
        for row in rows
        if row["subsidiary"] is not None
    ]
    groups.sort(key=lambda g: (-g["count"], g["label"].lower()))
    guests = sum(row["count"] for row in rows if row["subsidiary"] is None)
    if guests:
        groups.append({"key": GUESTS, "label": GUESTS_LABEL, "count": guests})
    return groups


def holders(licence: Licence, entity: str = "", search: str = ""):
    """Personnes de la licence, filtrées par entité (pk ou « invites ») et par nom ou e-mail."""
    people = licence.assigned_users.select_related("subsidiary", "site").order_by(
        "display_name", "email"
    )
    if entity == GUESTS:
        people = people.filter(subsidiary__isnull=True)
    elif entity.isdigit():
        people = people.filter(subsidiary_id=int(entity))
    for word in search.split():
        people = people.filter(
            Q(display_name__icontains=word) | Q(email__icontains=word) | Q(upn__icontains=word)
        )
    return people
