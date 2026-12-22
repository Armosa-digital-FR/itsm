"""Onglet « Arrivées & départs » (FR-090 à FR-097).

Les RH déclarent et suivent ; les techniciens prennent le dossier et cochent la checklist.
"""

from django.contrib import messages
from django.core.exceptions import ValidationError
from django.db.models import Count, Q
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from core.auth import onboarding_required, technician_required
from directory.models import Account, DirectoryUser

from . import services
from .forms import ArrivalForm, DepartureForm, StepForm
from .models import Movement, Step

TABS = [
    ("en_cours", "En cours"),
    ("termines", "Terminés"),
    ("annules", "Annulés"),
]
KINDS = [("", "Tous"), ("arrivee", "Arrivées"), ("depart", "Départs")]


def _with_progress(queryset):
    return queryset.annotate(
        steps_total=Count("steps", distinct=True),
        steps_done=Count("steps", filter=Q(steps__done_at__isnull=False), distinct=True),
    ).select_related("employee", "subsidiary", "site", "assignee__directory_user")


def _tab_queryset(tab: str):
    base = Movement.objects.all()
    if tab == "termines":
        return base.filter(completed_at__isnull=False, cancelled_at=None).order_by("-completed_at")
    if tab == "annules":
        return base.filter(cancelled_at__isnull=False).order_by("-cancelled_at")
    return services.open_movements().order_by("effective_date", "pk")


@onboarding_required
def movement_list(request):
    tab = request.GET.get("onglet", "en_cours")
    tab = tab if tab in dict(TABS) else "en_cours"
    kind = request.GET.get("type", "")
    kind = kind if kind in dict(KINDS) else ""

    def filtered(qs):
        return qs.filter(kind=kind) if kind else qs

    tabs = [
        {"key": key, "label": label, "count": filtered(_tab_queryset(key)).count()}
        for key, label in TABS
    ]
    movements = list(_with_progress(filtered(_tab_queryset(tab)))[:200])
    return render(
        request,
        "onboarding/list.html",
        {"movements": movements, "tabs": tabs, "tab": tab, "kinds": KINDS, "kind": kind},
    )


def _departments() -> list[str]:
    return list(
        DirectoryUser.objects.filter(is_active=True)
        .exclude(department="")
        .order_by("department")
        .values_list("department", flat=True)
        .distinct()
    )


def _form_page(request, form, movement=None):
    is_arrival = isinstance(form, ArrivalForm)
    return render(
        request,
        "onboarding/form.html",
        {
            "form": form,
            "movement": movement,
            "is_arrival": is_arrival,
            "departments": _departments() if is_arrival else [],
            "selected_person": _selected(form, "manager" if is_arrival else "employee"),
        },
        status=422 if form.is_bound and form.errors else 200,
    )


def _selected(form, name):
    """Personne déjà choisie, pour réafficher la carte du sélecteur après une erreur."""
    value = form[name].value()
    if isinstance(value, DirectoryUser):
        return value
    try:
        return DirectoryUser.objects.filter(pk=int(value)).first() if value else None
    except (TypeError, ValueError):
        return None


def _declare(request, form_class, done_message):
    form = form_class(request.POST if request.method == "POST" else None)
    if request.method == "POST" and form.is_valid():
        movement = services.declare(form, request.user)
        messages.success(request, done_message.format(m=movement))
        return redirect("onboarding:detail", pk=movement.pk)
    return _form_page(request, form)


@onboarding_required
def arrival_new(request):
    return _declare(
        request,
        ArrivalForm,
        "Arrivée de {m.person_name} déclarée : les techniciens ont la checklist ({m.reference}).",
    )


@onboarding_required
def departure_new(request):
    return _declare(
        request,
        DepartureForm,
        "Départ de {m.person_name} déclaré : les techniciens interviendront à partir du "
        "{m.effective_date:%d/%m/%Y} ({m.reference}).",
    )


def _get(pk) -> Movement:
    return get_object_or_404(
        Movement.objects.select_related(
            "employee__subsidiary",
            "employee__site",
            "employee__manager",
            "subsidiary",
            "site",
            "manager",
            "assignee__directory_user",
            "created_by__directory_user",
        ),
        pk=pk,
    )


def _technicians():
    return [
        a
        for a in Account.objects.filter(is_active=True)
        .exclude(roles=[])
        .select_related("directory_user")
        .order_by("directory_user__display_name")
        if a.is_technician
    ]


def _detail_context(request, movement, **extra):
    steps = list(movement.steps.select_related("done_by__directory_user"))
    return {
        "movement": movement,
        "steps": steps,
        "done_count": sum(1 for s in steps if s.done_at),
        "locked": movement.steps_locked(),
        "can_check": request.user.is_technician and movement.cancelled_at is None,
        "step_form": extra.pop("step_form", None) or StepForm(),
        "technicians": _technicians() if request.user.is_technician else [],
        "licences": movement.licences.order_by("name") if movement.is_arrival else [],
        **extra,
    }


@onboarding_required
def movement_detail(request, pk):
    movement = _get(pk)
    if movement.is_open:
        services.sync_steps(movement, remove=False)  # nouveau matériel, modèle modifié…
        movement.refresh_from_db()
    return render(request, "onboarding/detail.html", _detail_context(request, movement))


@onboarding_required
def movement_edit(request, pk):
    movement = _get(pk)
    if not movement.is_open:
        messages.error(request, "Un dossier terminé ou annulé ne se modifie plus.")
        return redirect("onboarding:detail", pk=pk)
    form_class = ArrivalForm if movement.is_arrival else DepartureForm
    form = form_class(request.POST if request.method == "POST" else None, instance=movement)
    if request.method == "POST" and form.is_valid():
        services.update(form)
        messages.success(request, "Dossier modifié ; la checklist suit les changements.")
        return redirect("onboarding:detail", pk=pk)
    return _form_page(request, form, movement)


@onboarding_required
@require_POST
def movement_cancel(request, pk):
    movement = _get(pk)
    if movement.is_open:
        services.cancel(movement)
        messages.success(request, f"Dossier {movement.reference} annulé.")
    return redirect("onboarding:detail", pk=pk)


def _checklist(request, movement, error="", status=200, **extra):
    """Réponse aux actions sur la checklist : fragment pour HTMX, sinon retour à la fiche."""
    if request.headers.get("HX-Request"):
        movement.refresh_from_db()
        context = _detail_context(request, movement, error=error, **extra)
        return render(request, "onboarding/partials/checklist.html", context, status=status)
    if error:
        messages.error(request, error)
    return redirect("onboarding:detail", pk=movement.pk)


@technician_required
@require_POST
def step_toggle(request, pk, step_pk):
    movement = _get(pk)
    step = get_object_or_404(Step, pk=step_pk, movement=movement)
    try:
        services.toggle_step(step, request.user, done=request.POST.get("fait") == "1")
    except ValidationError as exc:
        return _checklist(request, movement, error=" ".join(exc.messages), status=422)
    return _checklist(request, movement)


@technician_required
@require_POST
def step_add(request, pk):
    movement = _get(pk)
    form = StepForm(request.POST)
    try:
        if not form.is_valid():
            raise ValidationError(form.errors["label"])
        services.add_step(movement, form.cleaned_data["label"])
    except ValidationError as exc:
        return _checklist(request, movement, error=" ".join(exc.messages), status=422)
    return _checklist(request, movement)


@technician_required
@require_POST
def step_delete(request, pk, step_pk):
    movement = _get(pk)
    step = get_object_or_404(Step, pk=step_pk, movement=movement)
    try:
        services.delete_step(step)
    except ValidationError as exc:
        return _checklist(request, movement, error=" ".join(exc.messages), status=422)
    return _checklist(request, movement)


@technician_required
@require_POST
def movement_assign(request, pk):
    movement = _get(pk)
    value = request.POST.get("technicien", "")
    if value == "moi":
        technician = request.user
    elif value == "":
        technician = None
    else:
        technician = next((t for t in _technicians() if str(t.pk) == value), None)
        if technician is None:
            messages.error(request, "Technicien introuvable.")
            return redirect("onboarding:detail", pk=pk)
    services.assign(movement, technician)
    messages.success(
        request,
        f"Dossier affecté à {technician.display_name}." if technician else "Dossier désaffecté.",
    )
    return redirect("onboarding:detail", pk=pk)
