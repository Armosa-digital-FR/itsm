"""Licences : postes consommés, dépassements, expirations (FR-064)."""

from datetime import timedelta

from django.db.models import Count, F, Q
from django.utils import timezone

from core.models import Settings
from directory.models import DirectoryUser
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
SEARCH_LIMIT = 10


def holders_by_entity(people) -> list[dict]:
    """Personnes occupant un poste, regroupées par entité (FR-064b).

    `people` : les personnes d'une licence (`licence.assigned_users.all()`) ou celles choisies
    sur une licence pas encore créée. Une personne sans entité (compte invité, prestataire…)
    est comptée dans « Invités », placé en dernier ; les entités sont triées du plus grand
    nombre de postes au plus petit.
    """
    rows = people.values("subsidiary", "subsidiary__name").annotate(count=Count("pk")).order_by()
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


def _matching(people, search: str):
    for word in search.split():
        people = people.filter(
            Q(display_name__icontains=word) | Q(email__icontains=word) | Q(upn__icontains=word)
        )
    return people


def holders(people, entity: str = "", search: str = ""):
    """Personnes filtrées par entité (pk ou « invites ») et par nom ou e-mail."""
    people = people.select_related("subsidiary", "site").order_by("display_name", "email")
    if entity == GUESTS:
        people = people.filter(subsidiary__isnull=True)
    elif entity.isdigit():
        people = people.filter(subsidiary_id=int(entity))
    return _matching(people, search)


def candidates(search: str, exclude):
    """Personnes actives à ajouter (FR-064c) : 2 caractères minimum, 10 résultats au plus."""
    if len(search.strip()) < 2:
        return DirectoryUser.objects.none()
    people = DirectoryUser.objects.filter(is_active=True).exclude(pk__in=exclude)
    return holders(people, search=search)[:SEARCH_LIMIT]
