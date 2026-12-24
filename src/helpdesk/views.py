"""Vues des tickets (contracts/ui-routes.md, section Tickets).

Les actions de la fiche répondent en HTMX par le fragment de la fiche (`#ticket`) ; sans
HTMX, elles redirigent vers la fiche. Une règle métier refusée renvoie 422 avec un message.
"""

import base64
import csv
from datetime import timedelta
from itertools import chain

from django.contrib import messages
from django.core.exceptions import ValidationError
from django.core.paginator import Paginator
from django.db.models import Avg, Case, Count, Exists, F, OuterRef, Q, Subquery, Sum, Value, When
from django.db.models.functions import Coalesce
from django.http import FileResponse, Http404, HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_http_methods, require_POST

from core import sorting
from core.auth import technician_required
from core.business_time import business_seconds_between, get_calendar, window_end
from core.models import Settings
from directory.models import Account

from .forms import (
    AssignForm,
    BulkAssignForm,
    CatalogSelectForm,
    CategoryQuickForm,
    DeadlineForm,
    EquipmentLinkForm,
    KnowledgeSearchForm,
    NoteForm,
    QualifyForm,
    RemoteSessionForm,
    RequesterForm,
    StatusForm,
    TicketCreateForm,
    TicketFilterForm,
    TimeEntryEditForm,
    TimeForm,
    ToolQuickForm,
)
from .mail.parsing import split_quoted
from .models import (
    Attachment,
    EmailMessage,
    Mention,
    Ticket,
    TicketEvent,
    TicketNote,
    TimeEntry,
)
from .services import (
    catalog,
    closure,
    knowledge,
    lifecycle,
    mentions,
    notifications,
    remote,
    sla,
    stats,
    timers,
)
from .services import remote_image as remote_image_service
from .services import tickets as svc

PAGE_SIZE = 50
TIMELINE_HIDDEN_EVENTS = {TicketEvent.Kind.NOTE, TicketEvent.Kind.FUSION_REPONSE}


def is_htmx(request) -> bool:
    return request.headers.get("HX-Request") == "true"


# --- Liste ------------------------------------------------------------------


S = Ticket.Status
# Onglets de la liste : à traiter / en cours / traités (retour MVP, FR-082).
TABS = {
    "a_traiter": [S.CREE],
    "en_cours": [S.PRIS_EN_COMPTE, S.ATTENTE_REPONSE, S.EN_ATTENTE],
    "traites": [S.RESOLU, S.FERME],
    "tous": None,
}
DEFAULT_TAB = "a_traiter"


def current_tab(form: TicketFilterForm) -> str:
    tab = form.cleaned_data.get("onglet") if form.is_valid() else ""
    return tab if tab in TABS else DEFAULT_TAB


def base_tickets(request, form: TicketFilterForm):
    """Tickets filtrés, hors onglet de statut."""
    qs = Ticket.objects.select_related(
        "requester",
        "subsidiary",
        "site",
        "assignee__directory_user",
        "assigned_group",
        "category__parent__parent",
        "tool",
    )
    data = form.cleaned_data if form.is_valid() else {}
    if data.get("priority"):
        qs = qs.filter(priority=data["priority"])
    assignee = data.get("assignee")
    if request.GET.get("view") == "dispatch":  # contrat ui-routes : file de dispatch
        assignee = "aucun"
    if assignee == "moi":
        qs = qs.filter(assignee=request.user)
    elif assignee == "mes_groupes":
        qs = qs.filter(assignee__isnull=True, assigned_group__members=request.user)
    elif assignee == "aucun":
        qs = qs.filter(assignee__isnull=True, assigned_group__isnull=True)
    elif assignee:
        qs = qs.filter(assignee_id=assignee)
    for name in ("group", "subsidiary", "site", "tool"):
        if data.get(name):
            qs = qs.filter(**{"assigned_group" if name == "group" else name: data[name]})
    if data.get("category"):
        cat = data["category"]
        qs = qs.filter(Q(category=cat) | Q(category__parent=cat) | Q(category__parent__parent=cat))
    if data.get("breached"):
        qs = qs.filter(ack_breached=True)
    if data.get("mon_temps"):
        qs = qs.filter(
            Exists(TimeEntry.objects.filter(ticket=OuterRef("pk"), technician=request.user))
        )
    if query := (data.get("q") or "").strip():
        text = (
            Q(title__icontains=query)
            | Q(requester__display_name__icontains=query)
            | Q(requester_email__icontains=query)
        )
        digits = query.upper().removeprefix("T-").lstrip("0")
        if digits.isdigit():
            text |= Q(number=int(digits))
        qs = qs.filter(text)
    return qs


def tab_counts(qs) -> dict[str, int]:
    aggregates = {
        name: Count("pk", filter=Q(status__in=statuses)) if statuses else Count("pk")
        for name, statuses in TABS.items()
    }
    return qs.order_by().aggregate(**aggregates)


def filtered_tickets(request, form: TicketFilterForm):
    tab = current_tab(form)
    qs = base_tickets(request, form)
    if TABS[tab]:
        qs = qs.filter(status__in=TABS[tab])
    if tab == "traites":
        return qs.order_by(F("resolved_at").desc(nulls_last=True), "-created_at")
    return qs.order_by(F("ack_due_at").asc(nulls_last=True), "-created_at")


def _rank(field: str, values) -> Case:
    return Case(*(When(**{field: v}, then=Value(i)) for i, v in enumerate(values)))


STATUS_ORDER = [S.CREE, S.PRIS_EN_COMPTE, S.ATTENTE_REPONSE, S.EN_ATTENTE, S.RESOLU, S.FERME]
PRIORITY_ORDER = [Ticket.Priority.HAUTE, Ticket.Priority.NORMALE, Ticket.Priority.BASSE]


def ticket_columns(tab: str) -> list[sorting.Column]:
    """Colonnes de la liste des tickets et leur tri (FR-085)."""
    C = sorting.Column
    date = (
        C("resolu", "Résolu", ("resolved_at",))
        if tab == "traites"
        else C("echeance", "Échéance", ("ack_due_at",))
    )
    return [
        C("numero", "N°", ("number",)),
        C("titre", "Titre", (sorting.text("title"),)),
        C("statut", "Statut", (_rank("status", STATUS_ORDER),)),
        C("priorite", "Priorité", (_rank("priority", PRIORITY_ORDER),)),
        C(
            "demandeur",
            "Demandeur",
            (sorting.text(Coalesce("requester__display_name", "requester_email")),),
        ),
        C(
            "entite",
            "Entité · site",
            (sorting.text("subsidiary__name"), sorting.text("site__name")),
        ),
        C(
            "assigne",
            "Assigné",
            (
                sorting.text("assignee__directory_user__display_name"),
                sorting.text("assigned_group__name"),
            ),
        ),
        C("cree", "Créé le", ("created_at",)),
        C("modifie", "Modifié le", ("last_activity_at",)),
        date,
        C("temps", "Temps", ("total_minutes",), hint="(le mien / total)"),
    ]


def sorted_tickets(request, form: TicketFilterForm, tab: str):
    """Tickets filtrés avec le temps passé, triés par la colonne choisie ou par défaut."""
    sort = sorting.parse(request, ticket_columns(tab))
    tickets = with_time(filtered_tickets(request, form), request.user)
    return sorting.apply(tickets, sort, tiebreak=("-created_at", "-pk")), sort


def annotate_deadlines(tickets) -> None:
    """Ajoute `sla_state` (depasse / bientot / ok / « ») à chaque ticket affiché."""
    now, cal, targets = timezone.now(), get_calendar(), sla.targets()
    for ticket in tickets:
        ticket.sla_state = sla.deadline_state(ticket, now, cal, targets)


def _minutes_subquery(**filters):
    return Subquery(
        TimeEntry.objects.filter(ticket=OuterRef("pk"), **filters)
        .order_by()
        .values("ticket")
        .annotate(total=Sum("minutes"))
        .values("total")[:1]
    )


# Événements automatiques qui ne comptent pas comme une modification du ticket.
AUTOMATIC_EVENTS = (TicketEvent.Kind.RAPPEL, TicketEvent.Kind.ALERTE_DELAI)


def last_activity_subquery():
    """Date de la dernière modification : dernier événement de l'historique (statut,
    affectation, note, réponse du demandeur…), hors rappels et alertes automatiques."""
    return Coalesce(
        Subquery(
            TicketEvent.objects.filter(ticket=OuterRef("pk"))
            .exclude(kind__in=AUTOMATIC_EVENTS)
            .order_by("-at")
            .values("at")[:1]
        ),
        F("created_at"),
    )


def with_time(queryset, user):
    """Annote `total_minutes`, `my_minutes` et `last_activity_at` (sous-requêtes : pas de
    doublons de jointure)."""
    return queryset.annotate(
        total_minutes=_minutes_subquery(),
        my_minutes=_minutes_subquery(technician=user),
        last_activity_at=last_activity_subquery(),
    )


@technician_required
def ticket_list(request):
    form = TicketFilterForm(request.GET or None)
    tab = current_tab(form)
    tickets, sort = sorted_tickets(request, form, tab)
    page = Paginator(tickets, PAGE_SIZE).get_page(request.GET.get("page"))
    annotate_deadlines(page.object_list)
    query = request.GET.copy()
    query.pop("page", None)
    filters = query.copy()
    filters.pop("onglet", None)
    counts = tab_counts(base_tickets(request, form))
    tabs = [
        {"key": key, "label": label, "count": counts[key], "active": key == tab}
        for key, label in TicketFilterForm.TAB_CHOICES
    ]
    context = {
        "form": form,
        "page": page,
        "query": query.urlencode(),
        "filters": filters.urlencode(),
        "tabs": tabs,
        "day_minutes": Settings.load().business_day_minutes,
        "tab": tab,
        "now": timezone.now(),
        "headers": sorting.headers(request, ticket_columns(tab), sort),
        "sort": sort.value,
        "htmx": is_htmx(request),
    }
    template = (
        "helpdesk/partials/ticket_table.html" if is_htmx(request) else ("helpdesk/ticket_list.html")
    )
    return render(request, template, context)


@technician_required
def ticket_export(request):
    form = TicketFilterForm(request.GET or None)
    response = HttpResponse(content_type="text/csv; charset=utf-8")
    response["Content-Disposition"] = (
        f'attachment; filename="tickets-{timezone.localdate():%Y%m%d}.csv"'
    )
    response.write("﻿")  # BOM : ouverture correcte dans Excel
    writer = csv.writer(response, delimiter=";")
    writer.writerow(
        [
            "Référence",
            "Titre",
            "Statut",
            "Priorité",
            "Type",
            "Catégorie",
            "Outil",
            "Demandeur",
            "E-mail demandeur",
            "Entité",
            "Site",
            "Assigné",
            "Groupe",
            "Canal",
            "Créé le",
            "Modifié le",
            "Pris en compte le",
            "Échéance",
            "Délai dépassé",
            "Résolu le",
            "Fermé le",
            "Délai de résolution (h ouvrées)",
            "Temps total (min)",
            "Mon temps (min)",
        ]
    )

    def fmt(value):
        return timezone.localtime(value).strftime("%d/%m/%Y %H:%M") if value else ""

    tickets, _ = sorted_tickets(request, form, current_tab(form))
    for t in tickets.iterator(chunk_size=500):
        writer.writerow(
            [
                t.reference,
                t.title,
                t.get_status_display(),
                t.get_priority_display(),
                t.get_type_display() if t.type else "",
                t.category.full_path if t.category else "",
                t.tool or "",
                t.requester or "",
                t.requester_email,
                t.subsidiary or "",
                t.site or "",
                t.assignee.display_name if t.assignee else "",
                t.assigned_group or "",
                t.get_channel_display(),
                fmt(t.created_at),
                fmt(t.last_activity_at),
                fmt(t.acknowledged_at),
                fmt(t.ack_due_at),
                "oui" if t.ack_breached else "non",
                fmt(t.resolved_at),
                fmt(t.closed_at),
                (
                    f"{t.resolution_business_minutes / 60:.1f}".replace(".", ",")
                    if t.resolution_business_minutes is not None
                    else ""
                ),
                t.total_minutes or 0,
                t.my_minutes or 0,
            ]
        )
    return response


# --- Création manuelle ------------------------------------------------------


@technician_required
def ticket_new(request):
    form = TicketCreateForm(
        request.POST or None,
        request.FILES or None,
        initial={"requester": request.GET.get("requester")},
    )
    if request.method == "POST" and form.is_valid():
        data = form.cleaned_data
        ticket = svc.create_manual(
            technician=request.user,
            requester=data["requester"],
            title=data["title"],
            description=data["description"],
            type=data["type"],
            category=data["category"],
            tool=data["tool"],
            priority=data["priority"],
            files=data["files"],
            equipment=data["equipment"],
            description_html=data["description_html"],
        )
        messages.success(request, f"Ticket {ticket.reference} créé ; le demandeur est prévenu.")
        return redirect("helpdesk:ticket_detail", number=ticket.number)
    requester = form["requester"].value()
    selected = None
    if requester:
        selected = form.fields["requester"].queryset.filter(pk=requester).first()
    return render(
        request,
        "helpdesk/ticket_new.html",
        {
            "form": form,
            "selected": selected,
            "category_quick": CategoryQuickForm(),
            "tool_quick": ToolQuickForm(),
        },
    )


# --- Fiche ------------------------------------------------------------------


def _get_ticket(number: int) -> Ticket:
    return get_object_or_404(
        Ticket.objects.select_related(
            "requester__subsidiary",
            "requester__site",
            "subsidiary",
            "site",
            "assignee__directory_user",
            "assigned_group",
            "category__parent__parent",
            "tool",
            "created_by__directory_user",
            "related_ticket",
        ),
        number=number,
    )


def not_inline(attachments, html: str) -> list:
    """Pièces jointes à lister : celles déjà affichées dans le texte (images) sont omises."""
    return [a for a in attachments if f"/attachments/{a.pk}/" not in (html or "")]


def _timeline(ticket: Ticket) -> list[dict]:
    notes = [
        {
            "type": "note",
            "at": n.created_at,
            "note": n,
            "main": split_quoted(n.body_text)[0],
            "quoted": split_quoted(n.body_text)[1],
            "files": not_inline(
                n.attachments.all(),
                n.body_html if n.direction != TicketNote.Direction.ENTRANT else "",
            ),
        }
        for n in ticket.notes.select_related(
            "author__directory_user", "email_message"
        ).prefetch_related("attachments", "mentions__account__directory_user")
    ]
    events = [
        {"type": "event", "at": e.at, "event": e}
        for e in ticket.events.select_related("actor__directory_user").exclude(
            kind__in=TIMELINE_HIDDEN_EVENTS
        )
    ]
    emails = [
        {"type": "email", "at": m.sent_at or m.created_at, "email": m}
        for m in ticket.emails.filter(direction=EmailMessage.Direction.SORTANT).exclude(
            kind=EmailMessage.Kind.NOTE_EXTERNE
        )
    ]
    return sorted(chain(notes, events, emails), key=lambda item: item["at"])


def _thread(timeline: list[dict]) -> list[dict]:
    """Fil de conversation : les événements consécutifs sont regroupés entre deux messages."""
    thread: list[dict] = []
    for item in timeline:
        if item["type"] == "note":
            thread.append(item)
        elif thread and thread[-1]["type"] == "events":
            thread[-1]["items"].append(item)
        else:
            thread.append({"type": "events", "items": [item]})
    return thread


def _steps(ticket: Ticket) -> list[dict]:
    """Frise en quatre étapes ; les deux attentes sont des sous-états de « En cours »."""
    S = Ticket.Status
    current = {S.CREE: 0, S.RESOLU: 2, S.FERME: 3}.get(ticket.status, 1)
    waiting = ticket.status in (S.ATTENTE_REPONSE, S.EN_ATTENTE)
    dates = (ticket.created_at, ticket.acknowledged_at, ticket.resolved_at, ticket.closed_at)
    names = ("Nouveau", "En cours", "Résolu", "Fermé")
    return [
        {
            "name": name,
            "at": at if index <= current else None,
            "state": "done" if index < current else "current" if index == current else "todo",
            "detail": ticket.get_status_display() if waiting and index == 1 else "",
        }
        for index, (name, at) in enumerate(zip(names, dates, strict=True))
    ]


ACTION_LABELS = {
    (Ticket.Status.CREE, Ticket.Status.PRIS_EN_COMPTE): "Prendre en compte",
    (Ticket.Status.ATTENTE_REPONSE, Ticket.Status.PRIS_EN_COMPTE): "Reprendre le traitement",
    (Ticket.Status.EN_ATTENTE, Ticket.Status.PRIS_EN_COMPTE): "Reprendre le traitement",
    (Ticket.Status.RESOLU, Ticket.Status.PRIS_EN_COMPTE): "Rouvrir le ticket",
}
TARGET_LABELS = {
    Ticket.Status.ATTENTE_REPONSE: "Attendre le demandeur",
    Ticket.Status.EN_ATTENTE: "Mettre en attente",
    Ticket.Status.RESOLU: "Résoudre le ticket",
    Ticket.Status.FERME: "Fermer le ticket",
}
# Action mise en avant (bouton principal) selon le statut courant.
PRIMARY_TARGET = {
    Ticket.Status.CREE: Ticket.Status.PRIS_EN_COMPTE,
    Ticket.Status.PRIS_EN_COMPTE: Ticket.Status.RESOLU,
    Ticket.Status.ATTENTE_REPONSE: Ticket.Status.PRIS_EN_COMPTE,
    Ticket.Status.EN_ATTENTE: Ticket.Status.PRIS_EN_COMPTE,
    Ticket.Status.RESOLU: Ticket.Status.FERME,
}


def _status_actions(ticket: Ticket, user, targets: list[str]) -> list[dict]:
    """Boutons du bandeau de statut, l'action principale en dernier (à droite)."""
    actions = []
    for target in targets:
        actions.append(
            {
                "kind": "resolve" if target == Ticket.Status.RESOLU else "status",
                "status": target,
                "label": ACTION_LABELS.get((ticket.status, target)) or TARGET_LABELS[target],
                "primary": PRIMARY_TARGET.get(ticket.status) == target,
            }
        )
    if ticket.status == Ticket.Status.CREE and ticket.assignee_id != user.pk:
        # Prendre le ticket = s'affecter + prise en compte s'il est qualifié (FR-023).
        actions = [{**a, "primary": False} for a in actions if a["status"] != "pris_en_compte"]
        actions.append({"kind": "take", "label": "Prendre le ticket", "primary": True})
    return sorted(actions, key=lambda a: a["primary"])


def _counter(base: int, since, now, cal) -> dict:
    """Compteur en secondes ouvrées ; il n'avance dans le navigateur que jusqu'à la fin de la
    plage ouvrée en cours (`tick_until`), et pas du tout s'il est arrêté."""
    if since is None:
        return {"seconds": base, "running": False, "tick_until": None}
    return {
        "seconds": base + business_seconds_between(since, now, cal),
        "running": True,
        "tick_until": window_end(now, cal),
    }


def _counters(ticket: Ticket, now) -> dict:
    cal = get_calendar()
    if ticket.resolved_at:
        opened = _counter(
            business_seconds_between(ticket.created_at, ticket.resolved_at, cal), None, now, cal
        )
    else:
        opened = _counter(0, ticket.created_at, now, cal)
    return {
        "treatment": _counter(ticket.treatment_seconds, ticket.treatment_started_at, now, cal),
        "opened": opened,
    }


def detail_context(request, ticket: Ticket, **extra) -> dict:
    main, quoted = split_quoted(ticket.description)
    resolve_form = extra.pop("resolve_form", None)
    annotate_deadlines([ticket])
    targets = sorted(lifecycle.allowed_targets(ticket))
    now = timezone.now()
    return {
        "ticket": ticket,
        "description_main": main,
        "description_quoted": quoted,
        "thread": _thread(_timeline(ticket)),
        "steps": _steps(ticket),
        "status_actions": _status_actions(ticket, request.user, targets),
        "counters": _counters(ticket, now),
        "initial_attachments": not_inline(
            ticket.attachments.filter(note__isnull=True, in_resolution=False),
            ticket.description_html,
        ),
        "htmx": is_htmx(request),
        "time": svc.time_totals(ticket, request.user),
        "time_entries": ticket.time_entries.select_related("technician__directory_user").order_by(
            "-date", "-created_at"
        ),
        "day_minutes": Settings.load().business_day_minutes,
        "equipment": ticket.equipment.select_related("type", "site"),
        "requester_equipment": (
            ticket.requester.equipment.exclude(pk__in=ticket.equipment.values("pk")).select_related(
                "type"
            )
            if ticket.requester_id
            else []
        ),
        "missing": lifecycle.missing_qualification(ticket),
        "qualify_form": extra.pop("qualify_form", None)
        or QualifyForm(
            initial={
                "type": ticket.type,
                "category": ticket.category_id,
                "tool": ticket.tool_id,
                "priority": ticket.priority,
                "subsidiary": ticket.subsidiary_id,
                "site": ticket.site_id,
                "requester": ticket.requester_id,
            }
        ),
        "assign_form": extra.pop("assign_form", None)
        or AssignForm(
            initial={
                "assignee": ticket.assignee_id,
                "group": ticket.assigned_group_id,
            }
        ),
        "requester_form": extra.pop("requester_form", None) or RequesterForm(),
        "deadline_form": extra.pop("deadline_form", None)
        or DeadlineForm(initial={"ack_due_at": ticket.ack_due_at}),
        "forwarded_requester": svc.forwarded_requester(ticket),
        "forwarded_by": svc.forwarded_by(ticket),
        "note_form": extra.pop("note_form", None) or NoteForm(initial={"cc": _last_cc(ticket)}),
        "resolve_form": resolve_form
        or StatusForm(
            initial={
                "status": Ticket.Status.RESOLU,
                "resolution": ticket.resolution,
                "resolution_html": ticket.resolution_html,
            }
        ),
        "remote_form": extra.pop("remote_form", None) or RemoteSessionForm(ticket=ticket),
        "remote_sessions": ticket.remote_sessions.select_related(
            "technician__directory_user", "equipment"
        ),
        "time_form": extra.pop("time_form", None) or TimeForm(),
        "category_quick": CategoryQuickForm(),
        "tool_quick": ToolQuickForm(),
        "mentionable": [
            {"name": a.display_name, "email": a.email}
            for a in mentions.mentionable()
            if a.pk != request.user.pk
        ],
        # Après une erreur, la saisie est réaffichée en texte ; sinon la résolution enregistrée
        # (images comprises) préremplit l'éditeur.
        "resolution_initial_html": "" if resolve_form else ticket.resolution_html,
        "now": now,
        **extra,
    }


def render_detail(request, ticket: Ticket, status: int = 200, **extra):
    ticket.refresh_from_db()
    template = (
        "helpdesk/partials/ticket_body.html"
        if is_htmx(request)
        else ("helpdesk/ticket_detail.html")
    )
    return render(request, template, detail_context(request, ticket, **extra), status=status)


@technician_required
def ticket_detail(request, number: int):
    ticket = _get_ticket(number)
    svc.mark_read(ticket, request.user)
    mentions.mark_read(request.user, ticket)
    return render(request, "helpdesk/ticket_detail.html", detail_context(request, ticket))


def _done(request, ticket: Ticket, message: str = ""):
    if is_htmx(request):
        return render_detail(request, ticket, flash=message)
    if message:
        messages.success(request, message)
    return redirect("helpdesk:ticket_detail", number=ticket.number)


def _last_cc(ticket: Ticket) -> list[str]:
    """Copie de la dernière réponse au demandeur, reprise pour la suivante (FR-014h)."""
    last = (
        EmailMessage.objects.filter(ticket=ticket, kind=EmailMessage.Kind.NOTE_EXTERNE)
        .order_by("-created_at")
        .values_list("cc_addresses", flat=True)
        .first()
    )
    return last or []


def _error(request, ticket: Ticket, error, **forms):
    text = "; ".join(error.messages) if isinstance(error, ValidationError) else str(error)
    return render_detail(request, ticket, status=422, error=text, **forms)


@technician_required
@require_POST
def ticket_qualify(request, number: int):
    ticket = _get_ticket(number)
    form = QualifyForm(request.POST)
    if not form.is_valid():
        return _error(request, ticket, "Qualification invalide.", qualify_form=form)
    data = form.cleaned_data
    fields = {k: data[k] for k in ("type", "category", "tool", "priority", "subsidiary", "site")}
    if data.get("requester"):
        fields["requester"] = data["requester"]
    try:
        changed = svc.qualify(ticket, request.user, **fields)
    except ValidationError as exc:
        return _error(request, ticket, exc, qualify_form=form)
    return _done(request, ticket, "Qualification enregistrée." if changed else "")


@technician_required
@require_POST
def ticket_status(request, number: int):
    ticket = _get_ticket(number)
    form = StatusForm(request.POST)
    if not form.is_valid():
        return _error(request, ticket, "Statut inconnu.")
    data = form.cleaned_data
    try:
        if data["status"] == Ticket.Status.RESOLU:
            svc.resolve(ticket, request.user, data["resolution"], data["resolution_html"])
        else:
            lifecycle.change_status(ticket, data["status"], request.user)
    except lifecycle.InvalidTransition as exc:
        return _error(request, ticket, exc, resolve_form=form)
    return _done(request, ticket, f"Statut : {ticket.get_status_display()}.")


@technician_required
@require_POST
def ticket_delete(request, number: int):
    """Suppression définitive d'un ticket, sans trace (FR-014e)."""
    reference = svc.delete_ticket(_get_ticket(number))
    messages.success(request, f"Ticket {reference} supprimé définitivement.")
    return redirect("helpdesk:ticket_list")


@technician_required
@require_POST
def ticket_take(request, number: int):
    ticket = _get_ticket(number)
    svc.take(ticket, request.user)
    message = "Vous êtes responsable de ce ticket."
    if ticket.status == Ticket.Status.CREE:
        message += " Qualifiez-le pour le prendre en compte."
    return _done(request, ticket, message)


@technician_required
@require_POST
def ticket_assign(request, number: int):
    ticket = _get_ticket(number)
    form = AssignForm(request.POST)
    if not form.is_valid():
        return _error(
            request,
            ticket,
            ValidationError(form.non_field_errors() or "Affectation invalide."),
            assign_form=form,
        )
    svc.assign(ticket, request.user, form.cleaned_data["assignee"], form.cleaned_data["group"])
    return _done(request, ticket, "Affectation enregistrée.")


@technician_required
@require_POST
def ticket_requester(request, number: int):
    """Change le demandeur (FR-014i), par exemple après un transfert à la boîte support."""
    ticket = _get_ticket(number)
    form = RequesterForm(request.POST)
    if not form.is_valid():
        errors = [e for errs in form.errors.values() for e in errs]
        return _error(request, ticket, ValidationError(errors), requester_form=form)
    data = form.cleaned_data
    acknowledge = data["acknowledge"] and bool(data["requester"].email)
    if not svc.change_requester(ticket, request.user, data["requester"], acknowledge):
        return _done(request, ticket, "")
    text = f"Demandeur changé : {data['requester']}."
    if acknowledge and ticket.status in Ticket.OPEN_STATUSES:
        text += " L'accusé de réception lui est envoyé."
    return _done(request, ticket, text)


@technician_required
@require_POST
def ticket_deadline(request, number: int):
    """Modifie l'échéance de prise en compte (FR-037a)."""
    ticket = _get_ticket(number)
    if not ticket.is_open:
        return _error(request, ticket, "Ticket fermé ou résolu : l'échéance ne se modifie plus.")
    form = DeadlineForm(request.POST)
    if not form.is_valid():
        errors = [e for errs in form.errors.values() for e in errs]
        return _error(request, ticket, ValidationError(errors), deadline_form=form)
    value = form.cleaned_data["ack_due_at"]
    if not sla.set_ack_due(ticket, request.user, value):
        return _done(request, ticket, "")
    return _done(
        request, ticket, f"Échéance modifiée : {timezone.localtime(value):%d/%m/%Y %H:%M}."
    )


@technician_required
@require_POST
def ticket_note(request, number: int):
    ticket = _get_ticket(number)
    form = NoteForm(request.POST, request.FILES)
    if not form.is_valid():
        errors = [e for errs in form.errors.values() for e in errs]
        return _error(request, ticket, ValidationError(errors), note_form=form)
    data = form.cleaned_data
    external = data["visibility"] == TicketNote.Visibility.EXTERNE
    note = svc.add_note(
        ticket,
        request.user,
        data["visibility"],
        data["body"],
        data["files"],
        body_html=data["body_html"],
        cc=data["cc"] if external else (),
    )
    copied = note.email_message.cc_addresses if external and note.email_message else []
    text = "Note interne ajoutée."
    if external:
        text = "Note envoyée au demandeur" + (f" (copie : {', '.join(copied)})." if copied else ".")
    return _done(request, ticket, text)


@technician_required
@require_POST
def ticket_time(request, number: int):
    ticket = _get_ticket(number)
    form = TimeForm(request.POST)
    if not form.is_valid():
        errors = [e for errs in form.errors.values() for e in errs]
        return _error(request, ticket, ValidationError(errors), time_form=form)
    data = form.cleaned_data
    svc.add_time(ticket, request.user, data["date"], data["minutes"], data["comment"])
    return _done(request, ticket, f"{data['minutes']} min enregistrées.")


@technician_required
@require_POST
def ticket_equipment(request, number: int):
    ticket = _get_ticket(number)
    form = EquipmentLinkForm(request.POST)
    if not form.is_valid():
        return _error(request, ticket, "Équipement inconnu.")
    equipment = form.cleaned_data["equipment"]
    if form.cleaned_data["action"] == "lier":
        svc.link_equipment(ticket, request.user, equipment)
        return _done(request, ticket, f"{equipment} lié au ticket.")
    svc.unlink_equipment(ticket, request.user, equipment)
    return _done(request, ticket, f"{equipment} délié du ticket.")


@technician_required
@require_POST
def ticket_remote(request, number: int):
    """Déclare une prise en main TeamViewer réalisée (aucun lancement depuis l'ITSM)."""
    ticket = _get_ticket(number)
    form = RemoteSessionForm(request.POST, ticket=ticket)
    if not form.is_valid():
        errors = [e for errs in form.errors.values() for e in errs]
        return _error(request, ticket, ValidationError(errors), remote_form=form)
    data = form.cleaned_data
    try:
        remote.declare(
            ticket,
            request.user,
            data["equipment"],
            data["started_at"],
            data["ended_at"],
            data["comment"],
            request=request,
        )
    except ValidationError as exc:
        return _error(request, ticket, exc, remote_form=form)
    return _done(request, ticket, "Prise en main déclarée.")


@technician_required
@require_POST
def time_entry_edit(request, pk: int):
    entry = get_object_or_404(TimeEntry.objects.select_related("ticket"), pk=pk)
    ticket = _get_ticket(entry.ticket.number)
    form = TimeEntryEditForm(request.POST)
    if not form.is_valid():
        errors = [e for errs in form.errors.values() for e in errs]
        return _error(request, ticket, ValidationError(errors))
    data = form.cleaned_data
    timers.edit_time(
        entry, request.user, minutes=data["minutes"], comment=data["comment"], day=data["date"]
    )
    return _done(request, ticket, "Saisie de temps corrigée.")


@technician_required
@require_POST
def time_entry_delete(request, pk: int):
    entry = get_object_or_404(TimeEntry.objects.select_related("ticket"), pk=pk)
    ticket = _get_ticket(entry.ticket.number)
    timers.delete_time(entry, request.user)
    return _done(request, ticket, "Saisie de temps supprimée.")


@technician_required
def bulk_assign(request):
    form = BulkAssignForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        data = form.cleaned_data
        count = svc.bulk_reassign(
            data["from_technician"], request.user, data["assignee"], data["group"]
        )
        messages.success(request, f"{count} ticket(s) réaffecté(s).")
        return redirect("helpdesk:ticket_list")
    inactive = (
        Account.objects.filter(is_active=False, assigned_tickets__status__in=(Ticket.OPEN_STATUSES))
        .distinct()
        .select_related("directory_user")
    )
    return render(
        request,
        "helpdesk/bulk_assign.html",
        {"form": form, "inactive": inactive},
        status=422 if request.method == "POST" else 200,
    )


@technician_required
def attachment_download(request, pk: int):
    attachment = get_object_or_404(Attachment, pk=pk)
    inline = attachment.content_type.startswith("image/")
    return FileResponse(
        attachment.file.open("rb"),
        as_attachment=not inline,
        filename=attachment.filename,
        content_type=attachment.content_type or "application/octet-stream",
    )


ALERT_LIMIT = 3


@technician_required
def ticket_alerts(request):
    """Nouveaux tickets reçus par e-mail ou par l'agent (FR-084) et alertes d'arrivées et de
    départs (FR-098), interrogé par chaque page.

    `apres` et `dossiers_apres` sont les derniers identifiants déjà vus par le navigateur ;
    sans eux, la réponse donne seulement le point de départ (aucune alerte pour l'existant).
    """
    from onboarding import alerts as onboarding_alerts

    last = Ticket.objects.order_by("-pk").values_list("pk", flat=True).first() or 0
    movements_last = onboarding_alerts.last_alert_pk()
    base = {
        "last": last,
        "dossiers_last": movements_last,
        "unread": notifications.unread_count(request.user),
    }
    try:
        movements_after = int(request.GET["dossiers_apres"])
    except (KeyError, ValueError):
        movements = []
    else:  # arrivées et départs à gérer (FR-098)
        movements = onboarding_alerts.for_browser(request.user, movements_after, movements_last)
    try:
        after = int(request.GET["apres"])
    except (KeyError, ValueError):
        return JsonResponse({**base, "count": 0, "tickets": [], "dossiers": movements})
    fresh = notifications.received().filter(pk__gt=after, pk__lte=last)
    tickets = [
        {
            "reference": t.reference,
            "title": t.title,
            "requester": str(t.requester or t.requester_email or ""),
            "url": reverse("helpdesk:ticket_detail", args=[t.number]),
        }
        for t in fresh.select_related("requester").order_by("pk")[:ALERT_LIMIT]
    ]
    return JsonResponse(
        {
            **base,
            "count": fresh.count() if len(tickets) == ALERT_LIMIT else len(tickets),
            "tickets": tickets,
            "dossiers": movements,
            "list_url": reverse("helpdesk:ticket_list") + "?onglet=a_traiter",
        }
    )


@technician_required
def notification_panel(request):
    """Contenu du centre de notifications (FR-084a), chargé à l'ouverture du panneau."""
    items = notifications.recent_for(request.user)
    return render(
        request,
        "helpdesk/partials/notifications.html",
        {
            "items": items,
            "today": timezone.localdate(),
            "last_ticket": notifications.last_shown(items, "ticket"),
            "last_movement": notifications.last_shown(items, "dossier"),
        },
    )


@technician_required
@require_POST
def notifications_seen(request):
    """Le panneau a été ouvert : les tickets affichés (jusqu'à `jusqu_a`) et les dossiers
    d'arrivée ou de départ affichés (jusqu'à `dossiers_jusqu_a`) sont lus."""
    try:
        up_to = int(request.POST["jusqu_a"])
        movements_up_to = int(request.POST.get("dossiers_jusqu_a") or 0)
    except (KeyError, ValueError):
        return JsonResponse({"error": "jusqu_a manquant"}, status=400)
    notifications.mark_seen(request.user, up_to, movements_up_to)
    return JsonResponse({"unread": notifications.unread_count(request.user)})


# --- Suivi des délais et du temps (US3) ------------------------------------------

TRACKING_PERIODS = {7: "7 jours", 30: "30 jours", 90: "90 jours", 365: "12 mois"}


@technician_required
def mention_list(request):
    """Mentions du technicien connecté (FR-014d) : non lues d'abord, puis les 100 dernières."""
    if request.method == "POST":
        count = mentions.mark_read(request.user)
        if count:
            messages.success(request, "Toutes vos mentions sont marquées comme lues.")
        return redirect("helpdesk:mentions")
    items = (
        Mention.objects.filter(account=request.user)
        .select_related("note__ticket", "note__author__directory_user")
        .order_by(F("read_at").desc(nulls_first=True), "-created_at")[:100]
    )
    return render(request, "helpdesk/mentions.html", {"mentions": items})


@technician_required
def tracking(request):
    try:
        days = int(request.GET.get("jours", 30))
    except ValueError:
        days = 30
    days = days if days in TRACKING_PERIODS else 30
    now = timezone.now()
    since = now - timedelta(days=days)

    measured = Ticket.objects.filter(created_at__gte=since, ack_due_at__isnull=False).filter(
        Q(acknowledged_at__isnull=False) | Q(ack_breached=True)
    )
    rates = []
    for priority, label in Ticket.Priority.choices:
        row = measured.filter(priority=priority).aggregate(
            total=Count("pk"), on_time=Count("pk", filter=Q(ack_breached=False))
        )
        rate = round(100 * row["on_time"] / row["total"]) if row["total"] else None
        resolved = Ticket.objects.filter(
            priority=priority, resolved_at__gte=since, resolution_business_minutes__isnull=False
        ).aggregate(avg=Avg("resolution_business_minutes"), count=Count("pk"))
        rates.append(
            {
                "priority": priority,
                "label": label,
                **row,
                "rate": rate,
                "avg_resolution": round(resolved["avg"]) if resolved["avg"] is not None else None,
                "resolved_count": resolved["count"],
            }
        )

    p = stats.period(days, now)
    return render(
        request,
        "helpdesk/tracking.html",
        {
            "rates": rates,
            "overview": stats.overview(p),
            "activity": stats.activity(p),
            "technicians": stats.technicians(p),
            "breakdowns": stats.breakdowns(p),
            "requesters": stats.top_requesters(p),
            "days": days,
            "period_label": TRACKING_PERIODS[days],
            "periods": TRACKING_PERIODS,
            "day_minutes": Settings.load().business_day_minutes,
        },
    )


# --- Base de résolution (US6) ------------------------------------------------------


@technician_required
def knowledge_search(request):
    form = KnowledgeSearchForm(request.GET or None)
    results = None
    if form.is_valid() and any(form.cleaned_data.values()):
        data = form.cleaned_data
        results = Paginator(
            knowledge.search(
                data["q"],
                category=data["category"],
                tool=data["tool"],
                subsidiary=data["subsidiary"],
                date_from=data["date_from"],
                date_to=data["date_to"],
            ),
            25,
        ).get_page(request.GET.get("page"))
    query = request.GET.copy()
    query.pop("page", None)
    return render(
        request,
        "helpdesk/knowledge.html",
        {"form": form, "results": results, "query": query.urlencode()},
    )


@technician_required
def ticket_suggestions(request, number: int):
    ticket = _get_ticket(number)
    return render(
        request,
        "helpdesk/partials/suggestions.html",
        {"suggestions": knowledge.suggestions(ticket), "ticket": ticket},
    )


QUICK_KINDS = {
    "category": (CategoryQuickForm, "new_category_name", "new_category_parent"),
    "tool": (ToolQuickForm, "new_tool_name", "new_tool_group"),
}


@technician_required
@require_POST
def quick_create(request, kind: str):
    """Création d'une catégorie ou d'un outil depuis sa liste déroulante (FR-019a) : renvoie la
    liste à jour avec le nouvel élément sélectionné."""
    if kind not in QUICK_KINDS:
        raise Http404
    form_class, name_field, link_field = QUICK_KINDS[kind]
    quick = form_class(request.POST)
    created = None
    if quick.is_valid():
        create = catalog.create_category if kind == "category" else catalog.create_tool
        options = {"category": quick.cleaned_data["new_tool_category"]} if kind == "tool" else {}
        try:
            created = create(
                request.user,
                quick.cleaned_data[name_field],
                quick.cleaned_data[link_field],
                request=request,
                **options,
            )
        except ValidationError as exc:
            for message in exc.messages:
                quick.add_error(name_field, message)
    select = CatalogSelectForm(
        initial={kind: created.pk} if created else {kind: request.POST.get(kind)}
    )
    context = {
        "kind": kind,
        "field": select[kind],
        "quick_form": form_class() if created else quick,
        "created": created,
        "open": created is None,
    }
    return render(
        request,
        "helpdesk/partials/quick_select.html",
        context,
        status=200 if created else 422,
    )


@technician_required
@require_POST
def remote_image(request):
    """Image d'un contenu collé que le navigateur ne peut pas lire (FR-014c) : le serveur la
    télécharge et la renvoie en `data:` ; l'éditeur l'intègre comme une capture collée."""
    try:
        image = remote_image_service.fetch(request.POST.get("url", ""))
    except remote_image_service.RemoteImageError as exc:
        return JsonResponse({"error": str(exc)}, status=422)
    encoded = base64.b64encode(image.content).decode()
    return JsonResponse({"data_url": f"data:{image.content_type};base64,{encoded}"})


@require_http_methods(["GET", "POST"])
def requester_close(request, token):
    """Page publique (lien signé des e-mails) : le demandeur clôture sa demande (FR-033a).

    L'ouverture du lien ne change rien ; seule la confirmation (POST) ferme le ticket.
    """
    ticket = closure.ticket_from_token(token)
    if ticket is None:
        return render(request, "helpdesk/requester_close.html", {"state": "invalid"}, status=404)
    state = "confirm" if closure.can_close(ticket) else "closed"
    if request.method == "POST" and state == "confirm":
        closure.close_by_requester(ticket)
        state = "done"
    return render(request, "helpdesk/requester_close.html", {"ticket": ticket, "state": state})
