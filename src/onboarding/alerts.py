"""Alertes aux techniciens pour les arrivées et départs (FR-098).

Trois moments : la déclaration (tous les techniciens, sauf le déclarant) ; le jour de la fin
du contrat d'un départ ; quelques jours ouvrés avant une arrivée dont la checklist n'est pas
terminée. Ces deux derniers vont au technicien du dossier, ou à tous s'il n'est pas affecté.
Chaque alerte part par e-mail et s'affiche en notification Windows dans l'ITSM (FR-084) ;
une seule fois par dossier et par type.
"""

from datetime import date, timedelta

from django.db import IntegrityError, transaction
from django.urls import reverse
from django.utils import timezone

from core.business_time import get_calendar
from core.models import Settings
from directory.models import Account
from helpdesk.mail.outbound import send_technician_alert

from .models import Movement, MovementAlert, Step

K = MovementAlert.Kind
BROWSER_LIMIT = 3


def technicians() -> list[Account]:
    return [
        account
        for account in Account.objects.filter(is_active=True)
        .exclude(roles=[])
        .select_related("directory_user")
        if account.is_technician
    ]


def _recipients(movement: Movement, kind: str) -> list[Account]:
    if kind == K.DECLARATION:
        return [t for t in technicians() if t.pk != movement.created_by_id]
    if movement.assignee_id and movement.assignee.is_active:
        return [movement.assignee]
    return technicians()


def _progress(movement: Movement) -> str:
    steps = list(movement.steps.all())
    done = sum(1 for step in steps if step.done_at)
    plural = "s" if done > 1 else ""
    return f"Checklist : {done} étape{plural} faite{plural} sur {len(steps)}."


def _where(movement: Movement) -> str:
    if movement.is_arrival:
        parts = [movement.job_title, str(movement.subsidiary or ""), str(movement.site or "")]
    else:
        e = movement.employee
        parts = [e.job_title, str(e.subsidiary or ""), str(e.site or "")]
    return " · ".join(p for p in parts if p)


def _needs(movement: Movement) -> str:
    items = [
        label
        for flag, label in (
            (movement.needs_laptop, "PC portable"),
            (movement.needs_screen, "écran"),
            (
                movement.needs_phone,
                f"téléphone {movement.get_phone_os_display()}".strip(),
            ),
        )
        if flag
    ]
    licences = movement.software_labels
    lines = [f"Matériel : {', '.join(items) if items else 'aucun'}."]
    if licences:
        lines.append(f"Licences : {', '.join(licences)}.")
    if movement.shared_mailboxes.strip():
        lines.append(f"Boîtes génériques : {movement.shared_mailboxes.strip()}.")
    return "\n".join(lines)


def message(movement: Movement, kind: str, step: Step | None = None) -> tuple[str, str]:
    """(objet, corps) de l'alerte."""
    name, day = movement.person_name, f"{movement.effective_date:%d/%m/%Y}"
    where = _where(movement)
    if kind == K.ETAPE_DIFFEREE:
        what = "Arrivée" if movement.is_arrival else "Départ"
        return (
            f"À faire : {step.label} ({name})",
            "\n".join(
                filter(
                    None,
                    [
                        f"{what} de {name} ({movement.date_label.lower()} le {day}).",
                        where,
                        f"Étape prévue à partir du {step.available_on:%d/%m/%Y}.",
                    ],
                )
            ),
        )
    by = f"Déclaré par {movement.created_by.display_name}." if movement.created_by_id else ""
    if kind == K.DECLARATION and movement.is_arrival:
        subject = f"Arrivée à préparer : {name} le {day}"
        body = "\n".join(filter(None, [by, where, _needs(movement), _progress(movement)]))
    elif kind == K.DECLARATION:
        subject = f"Départ déclaré : {name}, fin du contrat le {day}"
        body = "\n".join(
            filter(
                None,
                [by, where, f"Les étapes se font à partir du {day}.", _progress(movement)],
            )
        )
    elif kind == K.FIN_CONTRAT:
        subject = f"Départ à traiter : {name} (fin du contrat le {day})"
        body = "\n".join(
            filter(None, [where, "La checklist du départ peut être faite.", _progress(movement)])
        )
    else:
        subject = f"Arrivée proche : {name} le {day}"
        body = "\n".join(
            filter(None, [where, "La checklist n'est pas terminée.", _progress(movement)])
        )
    return subject, body


def link(movement: Movement) -> tuple[str, str]:
    return (
        f"Ouvrir le dossier {movement.reference}",
        reverse("onboarding:detail", args=[movement.pk]),
    )


def raise_alert(
    movement: Movement, kind: str, send: bool = True, step: Step | None = None
) -> MovementAlert | None:
    """Enregistre et envoie l'alerte, sauf si elle l'a déjà été pour ce dossier (ou cette
    étape)."""
    try:
        with transaction.atomic():
            alert = MovementAlert.objects.create(movement=movement, kind=kind, sent=send, step=step)
    except IntegrityError:
        return None
    if send:
        emails = [account.email for account in _recipients(movement, kind) if account.email]
        subject, body = message(movement, kind, step)
        send_technician_alert(emails, subject, body, link=link(movement))
    return alert


def reminder_date(movement: Movement, days: int, cal=None) -> date:
    """Date du rappel : `days` jours ouvrés avant l'entrée en fonction."""
    cal = cal or get_calendar()
    current, left = movement.effective_date, days
    while left > 0:
        current -= timedelta(days=1)
        if cal.is_business_day(current):
            left -= 1
    return current


def is_due(movement: Movement, today: date, days: int, cal=None) -> str | None:
    """Type d'alerte d'échéance due pour ce dossier ouvert, ou None."""
    if not movement.is_open:
        return None
    if not movement.is_arrival:
        return K.FIN_CONTRAT if today >= movement.effective_date else None
    return K.RAPPEL_ARRIVEE if today >= reminder_date(movement, days, cal) else None


def deferred_due(movement: Movement, today: date) -> list[Step]:
    """Étapes différées (ex. M+3) non faites dont la date est arrivée."""
    if not movement.is_open:
        return []
    return list(
        movement.steps.filter(done_at=None, available_on__isnull=False, available_on__lte=today)
    )


def on_declared(movement: Movement) -> None:
    """Déclaration : une alerte ; si l'échéance est déjà là, elle est notée sans second envoi."""
    raise_alert(movement, K.DECLARATION)
    conf = Settings.load()
    today = timezone.localdate()
    kind = is_due(movement, today, conf.onboarding_reminder_business_days)
    if kind:
        raise_alert(movement, kind, send=False)
    for step in deferred_due(movement, today):
        raise_alert(movement, K.ETAPE_DIFFEREE, send=False, step=step)


def send_due_alerts(today: date | None = None) -> int:
    """Tâche planifiée : fin de contrat des départs, rappel avant les arrivées, étapes
    différées arrivées à leur date."""
    today = today or timezone.localdate()
    days = Settings.load().onboarding_reminder_business_days
    cal = get_calendar()
    sent = 0
    movements = Movement.objects.filter(completed_at=None, cancelled_at=None).select_related(
        "employee", "subsidiary", "site", "assignee__directory_user", "created_by"
    )
    for movement in movements:
        kind = is_due(movement, today, days, cal)
        if kind and raise_alert(movement, kind):
            sent += 1
        for step in deferred_due(movement, today):
            if raise_alert(movement, K.ETAPE_DIFFEREE, step=step):
                sent += 1
    return sent


def for_browser(account, after: int, until: int) -> list[dict]:
    """Alertes envoyées entre `after` (exclu) et `until` qui concernent ce technicien
    (notification Windows)."""
    alerts = (
        MovementAlert.objects.filter(pk__gt=after, pk__lte=until, sent=True)
        .select_related("movement__employee", "movement__created_by__directory_user", "step")
        .order_by("pk")
    )
    result = []
    for alert in alerts:
        movement = alert.movement
        if alert.kind == K.DECLARATION:
            if movement.created_by_id == account.pk:
                continue
        elif movement.assignee_id not in (None, account.pk):
            continue
        subject, _ = message(movement, alert.kind, alert.step)
        result.append(
            {
                "title": subject,
                "body": movement.reference,
                "url": reverse("onboarding:detail", args=[movement.pk]),
                "tag": f"itsm-{movement.reference}-{alert.kind}-{alert.step_id or ''}",
            }
        )
    return result[:BROWSER_LIMIT]


def last_alert_pk() -> int:
    return MovementAlert.objects.order_by("-pk").values_list("pk", flat=True).first() or 0
