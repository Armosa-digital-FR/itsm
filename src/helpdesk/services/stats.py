"""Statistiques de l'onglet Suivi (FR-037b) : volumes, délais, charge par technicien.

Toutes les durées sont en minutes ouvrées (celles enregistrées sur le ticket à la prise en
compte et à la résolution). Une période couvre les `days` derniers jours ; la précédente, les
`days` jours d'avant, pour la tendance.
"""

from collections import Counter
from dataclasses import dataclass
from datetime import datetime, timedelta
from statistics import median

from django.db.models import Count, Q
from django.db.models.functions import TruncDate, TruncMonth, TruncWeek
from django.utils import timezone

from directory.models import Account
from helpdesk.models import Category, Ticket, TicketEvent, TimeEntry

TOP = 8  # au-delà, les plus petits groupes sont réunis dans « Autres »


@dataclass(frozen=True)
class Period:
    days: int
    since: datetime
    until: datetime

    @property
    def previous_since(self) -> datetime:
        return self.since - timedelta(days=self.days)


def period(days: int, now: datetime | None = None) -> Period:
    now = now or timezone.now()
    return Period(days, now - timedelta(days=days), now)


def _durations(values) -> dict:
    values = [v for v in values if v is not None]
    if not values:
        return {"avg": None, "median": None, "count": 0}
    return {
        "avg": round(sum(values) / len(values)),
        "median": round(median(values)),
        "count": len(values),
    }


TREND_MIN = 10  # en dessous, un pourcentage d'évolution n'a pas de sens (« +1 300 % »)


def _trend(current: int, previous: int) -> int | None:
    """Évolution en % par rapport à la période précédente (None si trop peu de tickets)."""
    return round(100 * (current - previous) / previous) if previous >= TREND_MIN else None


def overview(p: Period) -> dict:
    """Indicateurs de tête : volumes, stock, délais, réouvertures."""
    created = Ticket.objects.filter(created_at__gte=p.since, created_at__lt=p.until)
    previous = Ticket.objects.filter(created_at__gte=p.previous_since, created_at__lt=p.since)
    resolved = Ticket.objects.filter(resolved_at__gte=p.since, resolved_at__lt=p.until)
    open_now = Ticket.objects.filter(status__in=Ticket.OPEN_STATUSES)
    measured = created.filter(ack_due_at__isnull=False).filter(
        Q(acknowledged_at__isnull=False) | Q(ack_breached=True)
    )
    sla = measured.aggregate(total=Count("pk"), on_time=Count("pk", filter=Q(ack_breached=False)))
    reopened = (
        TicketEvent.objects.filter(
            kind=TicketEvent.Kind.STATUT,
            old_value=Ticket.Status.RESOLU.label,
            at__gte=p.since,
            at__lt=p.until,
        )
        .exclude(new_value=Ticket.Status.FERME.label)
        .values("ticket")
        .distinct()
        .count()
    )
    resolved_count = resolved.count()
    created_count = created.count()
    previous_count = previous.count()
    return {
        "created": created_count,
        "created_previous": previous_count,
        "created_trend": _trend(created_count, previous_count),
        "resolved": resolved_count,
        "resolved_no_reply": resolved.filter(
            resolution_kind=Ticket.ResolutionKind.SANS_REPONSE
        ).count(),
        "open": open_now.count(),
        "open_unassigned": open_now.filter(assignee__isnull=True).count(),
        "open_waiting": open_now.filter(
            status__in=[Ticket.Status.ATTENTE_REPONSE, Ticket.Status.EN_ATTENTE]
        ).count(),
        "ack": _durations(
            Ticket.objects.filter(
                acknowledged_at__gte=p.since, acknowledged_at__lt=p.until
            ).values_list("ack_business_minutes", flat=True)
        ),
        "resolution": _durations(resolved.values_list("resolution_business_minutes", flat=True)),
        "on_time_rate": round(100 * sla["on_time"] / sla["total"]) if sla["total"] else None,
        "on_time_total": sla["total"],
        "reopened": reopened,
        "reopen_rate": round(100 * reopened / resolved_count) if resolved_count else None,
    }


def activity(p: Period) -> dict:
    """Tickets créés et résolus par jour (≤ 31 jours), semaine (≤ 92) ou mois."""
    if p.days <= 31:
        trunc, step, unit = TruncDate, "day", "jour"
    elif p.days <= 92:
        trunc, step, unit = TruncWeek, "week", "semaine"
    else:
        trunc, step, unit = TruncMonth, "month", "mois"

    def counts(field):
        rows = (
            Ticket.objects.filter(**{f"{field}__gte": p.since, f"{field}__lt": p.until})
            .annotate(bucket=trunc(field))
            .values("bucket")
            .annotate(n=Count("pk"))
        )
        return {_as_date(r["bucket"]): r["n"] for r in rows}

    created, resolved = counts("created_at"), counts("resolved_at")
    buckets = []
    day = _bucket_start(timezone.localdate(p.since), step)
    last = timezone.localdate(p.until)
    while day <= last:
        buckets.append(
            {
                "start": day,
                "label": _bucket_label(day, step),
                "created": created.get(day, 0),
                "resolved": resolved.get(day, 0),
            }
        )
        day = _next_bucket(day, step)
    peak = max([1] + [max(b["created"], b["resolved"]) for b in buckets])
    for b in buckets:
        b["created_pct"] = round(100 * b["created"] / peak, 1)
        b["resolved_pct"] = round(100 * b["resolved"] / peak, 1)
    return {
        "buckets": buckets,
        "unit": unit,
        "peak": peak,
        "first_label": buckets[0]["label"] if buckets else "",
        "last_label": buckets[-1]["label"] if buckets else "",
    }


def _as_date(value):
    return value.date() if isinstance(value, datetime) else value


def _bucket_start(day, step):
    if step == "week":
        return day - timedelta(days=day.weekday())
    if step == "month":
        return day.replace(day=1)
    return day


def _next_bucket(day, step):
    if step == "week":
        return day + timedelta(days=7)
    if step == "month":
        return (day.replace(day=28) + timedelta(days=4)).replace(day=1)
    return day + timedelta(days=1)


MONTHS = [
    "janv.",
    "févr.",
    "mars",
    "avr.",
    "mai",
    "juin",
    "juil.",
    "août",
    "sept.",
    "oct.",
    "nov.",
    "déc.",
]


def _bucket_label(day, step) -> str:
    if step == "month":
        return f"{MONTHS[day.month - 1]} {day.year}"
    if step == "week":
        return f"sem. du {day:%d/%m}"
    return f"{day:%d/%m}"


def technicians(p: Period) -> list[dict]:
    """Charge et délais par technicien : affectés, résolus, en cours, temps saisi."""
    rows: dict[int, dict] = {}

    def row(pk):
        return rows.setdefault(
            pk,
            {
                "pk": pk,
                "assigned": 0,
                "resolved": 0,
                "open": 0,
                "ack": [],
                "resolution": [],
                "minutes": 0,
            },
        )

    for pk, n in (
        Ticket.objects.filter(
            created_at__gte=p.since, created_at__lt=p.until, assignee__isnull=False
        )
        .values_list("assignee")
        .annotate(n=Count("pk"))
    ):
        row(pk)["assigned"] = n
    for pk, n in (
        Ticket.objects.filter(status__in=Ticket.OPEN_STATUSES, assignee__isnull=False)
        .values_list("assignee")
        .annotate(n=Count("pk"))
    ):
        row(pk)["open"] = n
    for pk, minutes in Ticket.objects.filter(
        resolved_at__gte=p.since, resolved_at__lt=p.until, assignee__isnull=False
    ).values_list("assignee", "resolution_business_minutes"):
        row(pk)["resolved"] += 1
        row(pk)["resolution"].append(minutes)
    for pk, minutes in Ticket.objects.filter(
        acknowledged_at__gte=p.since, acknowledged_at__lt=p.until, assignee__isnull=False
    ).values_list("assignee", "ack_business_minutes"):
        row(pk)["ack"].append(minutes)
    for pk, minutes in TimeEntry.objects.filter(
        date__gte=timezone.localdate(p.since), date__lte=timezone.localdate(p.until)
    ).values_list("technician", "minutes"):
        row(pk)["minutes"] += minutes

    names = {
        a.pk: a.display_name
        for a in Account.objects.filter(pk__in=rows).select_related("directory_user")
    }
    total_resolved = sum(r["resolved"] for r in rows.values()) or 1
    result = []
    for r in rows.values():
        r["name"] = names.get(r["pk"], "?")
        r["ack"] = _durations(r["ack"])["avg"]
        r["resolution"] = _durations(r["resolution"])["avg"]
        r["share"] = round(100 * r["resolved"] / total_resolved)
        result.append(r)
    result.sort(key=lambda r: (-r["resolved"], -r["open"], r["name"].lower()))
    return result


def _shares(counter: Counter, total: int) -> list[dict]:
    """Groupes triés, les plus petits réunis dans « Autres » au-delà de TOP."""
    items = sorted(counter.items(), key=lambda item: (-item[1], item[0].lower()))
    if len(items) > TOP:
        items = items[: TOP - 1] + [("Autres", sum(n for _, n in items[TOP - 1 :]))]
    peak = max([n for _, n in items] + [1])
    return [
        {
            "label": label,
            "count": n,
            "pct": round(100 * n / total) if total else 0,
            "bar": round(100 * n / peak, 1),
        }
        for label, n in items
    ]


def breakdowns(p: Period) -> list[dict]:
    """Répartition des tickets créés sur la période : catégorie, entité, outil, canal, type."""
    tickets = Ticket.objects.filter(created_at__gte=p.since, created_at__lt=p.until)
    total = tickets.count()
    roots = _category_roots()
    by_category, by_entity, by_tool, by_channel, by_type = (Counter() for _ in range(5))
    for category, entity, tool, channel, kind in tickets.values_list(
        "category", "subsidiary__name", "tool__name", "channel", "type"
    ):
        by_category[roots.get(category, "Non catégorisé")] += 1
        by_entity[entity or "Sans entité"] += 1
        by_tool[tool or "Sans outil"] += 1
        by_channel[Ticket.Channel(channel).label if channel else "—"] += 1
        by_type[Ticket.Type(kind).label if kind else "Non qualifié"] += 1
    return [
        {"title": "Par catégorie", "rows": _shares(by_category, total)},
        {"title": "Par entité", "rows": _shares(by_entity, total)},
        {"title": "Par outil", "rows": _shares(by_tool, total)},
        {"title": "Par type", "rows": _shares(by_type, total)},
        {"title": "Par canal", "rows": _shares(by_channel, total)},
    ]


def _category_roots() -> dict[int, str]:
    """Catégorie → nom de sa catégorie principale (les sous-catégories y sont regroupées)."""
    parents = dict(Category.objects.values_list("pk", "parent_id"))
    names = dict(Category.objects.values_list("pk", "name"))
    roots = {}
    for pk in parents:
        node = pk
        while parents.get(node):
            node = parents[node]
        roots[pk] = names[node]
    return roots


def top_requesters(p: Period, limit: int = 5) -> list[dict]:
    rows = (
        Ticket.objects.filter(created_at__gte=p.since, created_at__lt=p.until)
        .values("requester__display_name", "requester_email", "requester__subsidiary__name")
        .annotate(n=Count("pk"))
        .order_by("-n", "requester__display_name")[:limit]
    )
    return [
        {
            "name": r["requester__display_name"] or r["requester_email"] or "Inconnu",
            "entity": r["requester__subsidiary__name"] or "",
            "count": r["n"],
        }
        for r in rows
    ]
