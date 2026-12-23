"""Vues du parc et des licences (contracts/ui-routes.md, section Parc)."""

import csv
import unicodedata

from django.contrib import messages
from django.core.paginator import Paginator
from django.db.models import Q
from django.http import HttpResponse, HttpResponseBadRequest
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from core import sorting
from core.auth import admin_required, technician_required
from directory.models import DirectoryUser

from .forms import (
    EquipmentAssignForm,
    EquipmentCreateForm,
    EquipmentEditForm,
    EquipmentFilterForm,
    EquipmentPlanForm,
    LicenceForm,
    RenewalFilterForm,
)
from .models import Equipment, Licence, PersonEquipmentPlan
from .services import equipment as svc
from .services import licences, parc_import, renewal

PAGE_SIZE = 50


def is_htmx(request) -> bool:
    return request.headers.get("HX-Request") == "true"


def filtered_equipment(form: EquipmentFilterForm):
    qs = Equipment.objects.select_related("type", "site__subsidiary", "assigned_to__subsidiary")
    data = form.cleaned_data if form.is_valid() else {}
    for name in ("type", "status", "site", "source"):
        if data.get(name):
            qs = qs.filter(**{name: data[name]})
    if data.get("subsidiary"):
        sub = data["subsidiary"]
        qs = qs.filter(Q(site__subsidiary=sub) | Q(assigned_to__subsidiary=sub))
    if data.get("retire"):
        qs = qs.filter(intune_removed_at__isnull=False)
    if query := (data.get("q") or "").strip():
        qs = qs.filter(
            Q(name__icontains=query)
            | Q(x3_reference__icontains=query)
            | Q(serial_number__icontains=query.replace(" ", ""))
            | Q(model__icontains=query)
            | Q(assigned_to__display_name__icontains=query)
        )
    return qs.order_by("type__name", "name")


def equipment_columns() -> list[sorting.Column]:
    """Colonnes de la liste du parc et leur tri (FR-085)."""
    return [
        sorting.Column("nom", "Nom", (sorting.text("name"),)),
        sorting.Column("type", "Type", (sorting.text("type__name"),)),
        sorting.Column("statut", "Statut", ("status",)),
        sorting.Column(
            "entite",
            "Entité · site",
            (sorting.text("site__subsidiary__name"), sorting.text("site__name")),
        ),
        sorting.Column("affecte", "Affecté à", (sorting.text("assigned_to__display_name"),)),
        sorting.Column("serie", "N° de série", ("serial_number",)),
        sorting.Column("source", "Source", ("source",)),
    ]


def sorted_equipment(request, form: EquipmentFilterForm):
    sort = sorting.parse(request, equipment_columns())
    return sorting.apply(
        filtered_equipment(form), sort, tiebreak=(sorting.text("name"), "pk")
    ), sort


@technician_required
def equipment_list(request):
    form = EquipmentFilterForm(request.GET or None)
    equipment, sort = sorted_equipment(request, form)
    page = Paginator(equipment, PAGE_SIZE).get_page(request.GET.get("page"))
    query = request.GET.copy()
    query.pop("page", None)
    context = {
        "form": form,
        "page": page,
        "query": query.urlencode(),
        "headers": sorting.headers(request, equipment_columns(), sort),
        "sort": sort.value,
        "htmx": is_htmx(request),
        "tabs": parc_tabs("inventory:equipment_list"),
    }
    template = (
        "inventory/partials/equipment_table.html"
        if is_htmx(request)
        else ("inventory/equipment_list.html")
    )
    return render(request, template, context)


@technician_required
def equipment_export(request):
    form = EquipmentFilterForm(request.GET or None)
    response = HttpResponse(content_type="text/csv; charset=utf-8")
    response["Content-Disposition"] = (
        f'attachment; filename="parc-{timezone.localdate():%Y%m%d}.csv"'
    )
    response.write("﻿")
    writer = csv.writer(response, delimiter=";")
    writer.writerow(
        [
            "Nom",
            "Référence X3",
            "Type",
            "Source",
            "Statut",
            "Entité",
            "Site",
            "Affecté à",
            "Fabricant",
            "Modèle",
            "N° de série",
            "Système",
            "Retiré d'Intune",
            "Fin de garantie",
        ]
    )
    for e in sorted_equipment(request, form)[0].iterator(chunk_size=500):
        writer.writerow(
            [
                e.name,
                e.x3_reference,
                e.type,
                e.get_source_display(),
                e.get_status_display(),
                e.site.subsidiary or "",
                e.site,
                e.assigned_to or "",
                e.manufacturer,
                e.model,
                e.serial_number,
                f"{e.os} {e.os_version}".strip(),
                e.intune_removed_at.strftime("%d/%m/%Y") if e.intune_removed_at else "",
                e.warranty_end.strftime("%d/%m/%Y") if e.warranty_end else "",
            ]
        )
    return response


@technician_required
def equipment_new(request):
    form = EquipmentCreateForm(request.POST if request.method == "POST" else None)
    if request.method == "POST" and form.is_valid():
        data = dict(form.cleaned_data)
        equipment = svc.create_manual(
            request.user,
            type=data.pop("type"),
            site=data.pop("site"),
            status=data.pop("status"),
            name=data["x3_reference"],
            assigned_to=data.pop("assigned_to"),
            **data,
        )
        messages.success(request, f"{equipment.type} « {equipment} » ajouté au parc.")
        return redirect("inventory:equipment_detail", pk=equipment.pk)
    selected = form.cleaned_data.get("assigned_to") if form.is_bound and form.is_valid() else None
    return render(request, "inventory/equipment_new.html", {"form": form, "selected": selected})


@technician_required
def equipment_detail(request, pk: int):
    equipment = get_object_or_404(
        Equipment.objects.select_related(
            "type",
            "site__subsidiary",
            "assigned_to__subsidiary",
            "assigned_to__equipment_plan__pc_profile",
            "assigned_to__equipment_plan__phone_type",
            "intune_primary_user",
        ),
        pk=pk,
    )
    form = EquipmentEditForm(request.POST or None, instance=Equipment.objects.get(pk=pk))
    if request.method == "POST" and form.is_valid():
        changed = svc.update(equipment, request.user, form.cleaned_data)
        if changed:
            messages.success(request, "Équipement mis à jour.")
        return redirect("inventory:equipment_detail", pk=pk)
    return render(
        request,
        "inventory/equipment_detail.html",
        {
            "equipment": equipment,
            "form": form,
            "assign_form": EquipmentAssignForm(initial={"assigned_to": equipment.assigned_to_id}),
            "events": equipment.events.select_related("actor__directory_user").order_by("-at"),
            "tickets": equipment.tickets.order_by("-created_at")[:20],
            "licences": licences.with_usage(equipment.licences.all()),
            "renewal": _device_renewal(equipment),
        },
        status=422 if request.method == "POST" else 200,
    )


@technician_required
def equipment_assign(request, pk: int):
    equipment = get_object_or_404(Equipment, pk=pk)
    form = EquipmentAssignForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        svc.assign(
            equipment,
            request.user,
            form.cleaned_data["assigned_to"],
            back_to_stock=form.cleaned_data["back_to_stock"],
        )
        messages.success(request, "Affectation enregistrée.")
    return redirect("inventory:equipment_detail", pk=pk)


@technician_required
def person_equipment_choices(request):
    """Cases à cocher des équipements du demandeur (création manuelle de ticket, FR-017)."""
    person = DirectoryUser.objects.filter(pk=request.GET.get("requester") or None).first()
    items = person.equipment.select_related("type").order_by("type__name", "name") if person else []
    return render(
        request,
        "inventory/partials/person_equipment_choices.html",
        {"items": items, "person": person},
    )


# --- Licences -----------------------------------------------------------------------


@technician_required
def licence_list(request):
    rows = list(licences.with_usage().select_related("subsidiary").order_by("name"))
    limit = licences.expiry_limit()
    for licence in rows:
        licence.state = licences.licence_state(licence, limit)
    return render(request, "inventory/licence_list.html", {"licences": rows})


def _draft_people(values):
    """Personnes choisies sur une licence pas encore créée (champs cachés `assigned_users`)."""
    ids = {int(v) for v in values if str(v).isdigit()}
    return DirectoryUser.objects.filter(pk__in=ids, is_active=True)


def _people_context(request, licence, people, *, notice="", focus=False) -> dict:
    """Section « Personnes » (FR-064b/c), commune à la création et à la fiche d'une licence."""
    groups = licences.holders_by_entity(people)
    entity = request.GET.get("entite", "")
    if licence is None or entity not in {g["key"] for g in groups}:
        entity = ""
    search = request.GET.get("q", "").strip() if licence is not None else ""
    if licence is not None:
        licence.state = licences.licence_state(licence)
    return {
        "licence": licence,
        "draft": licence is None,
        "can_edit": licence is None or not licence.is_microsoft,
        "groups": groups,
        "entity": entity,
        "search": search,
        "holders_total": sum(g["count"] for g in groups),
        "holders": licences.holders(people, entity, search),
        "chosen": people.values_list("pk", flat=True) if licence is None else [],
        "equipment_count": licence.assigned_equipment.count() if licence is not None else 0,
        "people_url": reverse("inventory:licence_people", args=[licence.pk])
        if licence is not None
        else reverse("inventory:licence_people_draft"),
        "notice": notice,
        "focus": focus,
    }


@technician_required
def licence_new(request):
    form = LicenceForm(request.POST or None)
    people = _draft_people(request.POST.getlist("assigned_users"))
    if request.method == "POST" and form.is_valid():
        licence = form.save()
        licence.assigned_users.set(people)
        svc.record_event(licence, "creation", request.user, "", licence.name)
        messages.success(request, f"Licence « {licence} » créée.")
        return redirect("inventory:licence_detail", pk=licence.pk)
    context = {"form": form, **_people_context(request, None, people)}
    return render(request, "inventory/licence_form.html", context)


@technician_required
def licence_detail(request, pk: int):
    licence = get_object_or_404(Licence, pk=pk)
    form = LicenceForm(request.POST or None, instance=licence)
    if request.method == "POST" and form.is_valid():
        form.save()
        svc.record_event(licence, "modification", request.user, "", ", ".join(form.changed_data))
        messages.success(request, "Licence mise à jour.")
        return redirect("inventory:licence_detail", pk=pk)
    context = _people_context(request, licence, licence.assigned_users.all())
    if is_htmx(request) and request.method == "GET":
        return render(request, "inventory/partials/licence_holders.html", context)
    context["form"] = form
    context["events"] = licence.events.select_related("actor__directory_user").order_by("-at")
    return render(request, "inventory/licence_form.html", context)


@technician_required
@require_POST
def licence_people(request, pk: int | None = None):
    """Ajoute ou retire une personne (FR-064c). Sur une licence existante, c'est enregistré
    tout de suite et historisé ; à la création, seule la liste affichée change (elle est
    enregistrée avec la licence)."""
    licence = get_object_or_404(Licence, pk=pk) if pk is not None else None
    if licence is not None and licence.is_microsoft:
        return HttpResponseBadRequest("Personnes synchronisées depuis Microsoft 365.")
    value = request.POST.get("person", "")
    action = request.POST.get("action")
    if not value.isdigit() or action not in ("add", "remove"):
        return HttpResponseBadRequest("Demande invalide.")
    person = get_object_or_404(DirectoryUser, pk=int(value))
    if licence is not None:
        assigned = licence.assigned_users.filter(pk=person.pk).exists()
        if action == "add" and not assigned and person.is_active:
            licence.assigned_users.add(person)
            svc.record_event(licence, "affectation", request.user, "", f"ajout de {person}")
        elif action == "remove" and assigned:
            licence.assigned_users.remove(person)
            svc.record_event(licence, "affectation", request.user, "", f"retrait de {person}")
        people = licence.assigned_users.all()
    else:
        ids = set(
            _draft_people(request.POST.getlist("assigned_users")).values_list("pk", flat=True)
        )
        if action == "add" and person.is_active:
            ids.add(person.pk)
        else:
            ids.discard(person.pk)
        people = DirectoryUser.objects.filter(pk__in=ids)
    notice = f"{'Ajout' if action == 'add' else 'Retrait'} : {person}."
    if not is_htmx(request):
        messages.success(request, notice)
        return (
            redirect("inventory:licence_detail", pk=pk) if pk else redirect("inventory:licence_new")
        )
    context = _people_context(request, licence, people, notice=notice, focus=action == "add")
    context["oob"] = True
    if licence is not None:
        context["events"] = licence.events.select_related("actor__directory_user").order_by("-at")
    return render(request, "inventory/partials/licence_holders.html", context)


@technician_required
def licence_people_search(request):
    """Suggestions pour « Ajouter une personne » : personnes actives pas encore sur la licence."""
    licence = None
    if request.GET.get("licence", "").isdigit():
        licence = get_object_or_404(Licence, pk=int(request.GET["licence"]))
    if licence is not None:
        exclude = licence.assigned_users.values_list("pk", flat=True)
    else:
        exclude = _draft_people(request.GET.getlist("assigned_users")).values_list("pk", flat=True)
    query = request.GET.get("q", "")
    context = {
        "people": licences.candidates(query, exclude),
        "query": query.strip(),
        "people_url": reverse("inventory:licence_people", args=[licence.pk])
        if licence is not None
        else reverse("inventory:licence_people_draft"),
    }
    return render(request, "inventory/partials/licence_people_results.html", context)


# --- Renouvellement du parc (FR-066 à FR-066c) ----------------------------------------


def _device_renewal(equipment: Equipment):
    """Renouvellement d'un PC ou téléphone société (aucun pour un autre type ou un BYOD).

    Le cycle suit le profil PC (ou le type de téléphone) de la personne affectée.
    """
    if equipment.type.name not in renewal.PC_TYPES + renewal.PHONE_TYPES:
        return None
    if equipment.is_personal:
        return None
    person = equipment.assigned_to
    plan = getattr(person, "equipment_plan", None) if person else None
    return renewal.Context().renewal(equipment, plan)


@technician_required
@require_POST
def equipment_delete(request, pk: int):
    """Supprime un équipement depuis sa fiche (saisie en double, matériel sorti du parc)."""
    equipment = get_object_or_404(Equipment.objects.select_related("type"), pk=pk)
    label = f"{equipment.type} « {equipment} »"
    try:
        svc.delete(equipment, request.user, request=request)
    except svc.DeleteRefused as error:
        messages.error(request, str(error))
        return redirect("inventory:equipment_detail", pk=pk)
    messages.success(request, f"{label} supprimé du parc.")
    return redirect("inventory:equipment_list")


@technician_required
@require_POST
def equipment_for_sale(request, pk: int):
    """Marque (ou démarque) « À vendre » un PC non rattaché, depuis la liste (FR-066e)."""
    equipment = get_object_or_404(
        Equipment.objects.select_related("type", "assigned_to__equipment_plan"), pk=pk
    )
    for_sale = request.POST.get("for_sale") == "1"
    if for_sale and not renewal.can_be_sold(equipment):
        messages.error(request, "Seul un PC non rattaché peut être mis en vente.")
    elif svc.update(equipment, request.user, {"for_sale": for_sale}):
        messages.success(
            request, f"{equipment} {'marqué « À vendre »' if for_sale else 'retiré de la vente'}."
        )
    return redirect(reverse("inventory:renewal_unattached") + f"#equipement-{equipment.pk}")


@technician_required
@require_POST
def equipment_plan(request, entra_id):
    """Équipement prévu d'une personne, depuis sa fiche (FR-066)."""
    person = get_object_or_404(DirectoryUser, entra_id=entra_id)
    plan = PersonEquipmentPlan.objects.filter(person=person).first() or PersonEquipmentPlan(
        person=person
    )
    form = EquipmentPlanForm(request.POST, instance=plan)
    if form.is_valid():
        form.save()
        messages.success(request, "Équipement prévu enregistré.")
    else:
        messages.error(request, "Équipement prévu invalide.")
    return redirect(reverse("directory:person", args=[person.entra_id]) + "#equipement-prevu")


RENEWAL_TABS = [
    ("inventory:renewal_list", "Suivi des utilisateurs"),
    ("inventory:equipment_list", "Équipements"),
    ("inventory:renewal_summary", "Synthèse"),
    ("inventory:renewal_unattached", "Non rattachés"),
]


def parc_tabs(current: str) -> list[dict]:
    return [
        {"url": reverse(name), "label": label, "active": name == current}
        for name, label in RENEWAL_TABS
    ]


def renewal_columns() -> list[sorting.Column]:
    """Colonnes de la page Renouvellement ; le tri se fait en Python (valeurs calculées)."""
    C = sorting.Column
    return [
        C("personne", "Personne", ("x",)),
        C("entite", "Entité · site", ("x",)),
        C("profil", "Profil PC", ("x",)),
        C("pc", "PC", ("x",)),
        C("prio_pc", "Priorité PC", ("x",)),
        C("telephone", "Téléphone", ("x",)),
        C("prio_tel", "Priorité tél.", ("x",)),
        C("priorite", "Priorité globale", ("x",)),
    ]


def _fold(value) -> str:
    text = unicodedata.normalize("NFKD", str(value or ""))
    return "".join(c for c in text if not unicodedata.combining(c)).casefold()


RENEWAL_KEYS = {
    "personne": lambda r: _fold(r.person.display_name),
    "entite": lambda r: (
        _fold(r.person.subsidiary.name) if r.person.subsidiary else None,
        _fold(r.person.site.name) if r.person.site else "",
    ),
    "profil": lambda r: (r.profile.order, _fold(r.profile.name)) if r.profile else None,
    "pc": lambda r: r.pc.current.renewal_year if r.pc.current else None,
    "prio_pc": lambda r: r.pc.priority,
    "telephone": lambda r: r.phone.current.renewal_year if r.phone.current else None,
    "prio_tel": lambda r: r.phone.priority,
    "priorite": lambda r: r.priority,
}


def _sorted_rows(rows, sort: sorting.Sort):
    """Tri d'une liste calculée : valeurs vides en fin, dans les deux sens."""
    key = RENEWAL_KEYS.get(sort.column.key) if sort.column else RENEWAL_KEYS["priorite"]
    filled = [r for r in rows if key(r) is not None and key(r) != (None, "")]
    empty = [r for r in rows if r not in filled]
    filled.sort(key=lambda r: (key(r), _fold(r.person.display_name)), reverse=sort.descending)
    return filled + empty


def filtered_renewal(request, form: RenewalFilterForm):
    people = renewal.people()
    data = form.cleaned_data if form.is_valid() else {}
    if data.get("country"):
        people = people.filter(subsidiary__country=data["country"])
    if data.get("subsidiary"):
        people = people.filter(subsidiary=data["subsidiary"])
    if data.get("site"):
        people = people.filter(site=data["site"])
    if profile := data.get("profile"):
        matches = Q(equipment_plan__pc_profile=profile)
        if profile.is_default:
            matches |= Q(equipment_plan__isnull=True) | Q(equipment_plan__pc_profile__isnull=True)
        people = people.filter(matches)
    if query := (data.get("q") or "").strip():
        people = people.filter(Q(display_name__icontains=query) | Q(email__icontains=query))
    ctx = renewal.Context()
    rows = renewal.rows(people, ctx)
    if data.get("priority"):
        rows = [r for r in rows if r.priority == int(data["priority"])]
    if pc_priority := data.get("pc_priority"):  # priorité du PC seul (colonne PC)
        wanted = None if pc_priority == "aucun" else int(pc_priority)
        rows = [r for r in rows if r.pc.priority == wanted]
    sort = sorting.parse(request, renewal_columns())
    return _sorted_rows(rows, sort), sort, ctx


@technician_required
def renewal_list(request):
    form = RenewalFilterForm(request.GET or None)
    rows, sort, ctx = filtered_renewal(request, form)
    query = request.GET.copy()
    context = {
        "form": form,
        "rows": rows,
        "ctx": ctx,
        "query": query.urlencode(),
        "headers": sorting.headers(request, renewal_columns(), sort),
        "sort": sort.value,
        "htmx": is_htmx(request),
        "tabs": parc_tabs("inventory:renewal_list"),
    }
    template = (
        "inventory/partials/renewal_table.html" if is_htmx(request) else "inventory/renewal.html"
    )
    return render(request, template, context)


@technician_required
def renewal_export(request):
    form = RenewalFilterForm(request.GET or None)
    rows, _, ctx = filtered_renewal(request, form)
    response = HttpResponse(content_type="text/csv; charset=utf-8")
    response["Content-Disposition"] = (
        f'attachment; filename="renouvellement-{timezone.localdate():%Y%m%d}.csv"'
    )
    response.write("\ufeff")
    writer = csv.writer(response, delimiter=";")
    writer.writerow(
        [
            "Personne",
            "E-mail",
            "Pays",
            "Entité",
            "Site",
            "Profil PC",
            "PC",
            "PC – n° de série",
            "PC – mise en service",
            "PC – renouvellement",
            "PC – priorité",
            "PC – coût de référence",
            "Besoin téléphone",
            "Téléphone",
            "Tél. – IMEI",
            "Tél. – mise en service",
            "Tél. – renouvellement",
            "Tél. – priorité",
            "Tél. – coût de référence",
            "Priorité globale",
            "À récupérer",
            "Remarques",
        ]
    )
    for r in rows:
        pc, phone = r.pc.current, r.phone.current
        recover = [d.device.name for d in r.pc.to_recover + r.phone.to_recover]
        writer.writerow(
            [
                r.person.display_name,
                r.person.email,
                r.country,
                r.person.subsidiary or "",
                r.person.site or "",
                r.profile or "",
                f"{pc.device.name} ({pc.device.model})" if pc else "",
                pc.device.serial_number if pc else "",
                pc.start.year if pc and pc.start else "",
                pc.renewal_year if pc and pc.renewal_year else "",
                r.pc.label,
                r.pc.cost if r.pc.cost is not None else "",
                r.plan.get_phone_need_display(),
                f"{phone.device.name} ({phone.device.model})" if phone else "",
                phone.device.imei if phone else "",
                phone.start.year if phone and phone.start else "",
                phone.renewal_year if phone and phone.renewal_year else "",
                r.phone.label,
                r.phone.cost if r.phone.cost is not None else "",
                r.label,
                ", ".join(recover),
                r.plan.notes,
            ]
        )
    return response


@technician_required
def renewal_summary(request):
    ctx = renewal.Context()
    data = renewal.rows(ctx=ctx)
    return render(
        request,
        "inventory/renewal_summary.html",
        {
            "summary": renewal.summary(data, ctx),
            "ctx": ctx,
            "priorities": [renewal.LABELS[p] for p in renewal.PRIORITIES],
            "tabs": parc_tabs("inventory:renewal_summary"),
        },
    )


@technician_required
def renewal_unattached(request):
    ctx = renewal.Context()
    items = renewal.unattached(ctx)
    reasons = {}
    for item in items:
        reasons[item["reason_label"]] = reasons.get(item["reason_label"], 0) + 1
    return render(
        request,
        "inventory/renewal_unattached.html",
        {
            "items": items,
            "reasons": reasons,
            "ctx": ctx,
            "tabs": parc_tabs("inventory:renewal_unattached"),
        },
    )


def person_renewal_block(person) -> dict:
    """Bloc « Équipement prévu » de la fiche personne (FR-066)."""
    ctx = renewal.Context()
    result = renewal.person_renewal(person, ctx)
    return {
        "person": person,
        "renewal": result,
        "form": EquipmentPlanForm(instance=result.plan),
        "ctx": ctx,
    }


IMPORT_SESSION_KEY = "parc_import"
IMPORT_MAX_BYTES = 10 * 1024 * 1024


@admin_required
def renewal_import(request):
    """Import unique du suivi Excel du parc (FR-066d) : aperçu, puis enregistrement.

    Le fichier n'est pas conservé : seules les actions extraites restent en session entre
    l'aperçu et la confirmation.
    """
    report = None
    error = ""
    if request.method == "POST":
        action = request.POST.get("action")
        if action == "importer":
            report = request.session.pop(IMPORT_SESSION_KEY, None)
            if report is None:
                messages.error(request, "Aperçu expiré : renvoyez le fichier.")
                return redirect("inventory:renewal_import")
            counts = parc_import.apply(report, request.user)
            messages.success(
                request,
                f"Import terminé : {counts.get('plans', 0)} personne(s), "
                f"{counts.get('dated', 0)} date(s) de mise en service, "
                f"{counts.get('excluded', 0)} compte(s) hors parc.",
            )
            return redirect("inventory:renewal_list")
        if action == "annuler":
            request.session.pop(IMPORT_SESSION_KEY, None)
            return redirect("inventory:renewal_import")
        upload = request.FILES.get("fichier")
        if upload is None:
            error = "Choisissez le fichier Excel."
        elif upload.size > IMPORT_MAX_BYTES:
            error = "Fichier trop volumineux (10 Mo maximum)."
        else:
            try:
                report = parc_import.analyze(parc_import.read_workbook(upload))
            except parc_import.ImportFileError as exc:
                error = str(exc)
            else:
                request.session[IMPORT_SESSION_KEY] = report
    return render(
        request,
        "inventory/renewal_import.html",
        {
            "report": report,
            "error": error,
            "tabs": parc_tabs("inventory:renewal_list"),
        },
        status=422 if error else 200,
    )
