"""Dossiers d'arrivée et de départ : checklist, avancement, affectation (FR-090 à FR-097)."""

import uuid

from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from inventory.models import Equipment

from .models import Movement, Step, StepTemplate

C = StepTemplate.Condition


def _licences(movement: Movement):
    """Arrivée : licences demandées. Départ : licences de l'employé dans le parc."""
    if movement.is_arrival:
        return movement.licences.order_by("name")
    if not movement.employee_id:
        return []
    return movement.employee.licences.order_by("name")


def _equipment(movement: Movement):
    if movement.is_arrival or not movement.employee_id:
        return []
    return (
        Equipment.objects.filter(assigned_to=movement.employee)
        .select_related("type")
        .order_by("type__name", "name")
    )


def _equipment_name(equipment: Equipment) -> str:
    serial = f" (n° {equipment.serial_number})" if equipment.serial_number else ""
    return f"{equipment.type.name} {equipment.name}{serial}".strip()


FLAGS = {
    C.PC: lambda m: bool(m.needs_laptop),
    C.ECRAN: lambda m: bool(m.needs_screen),
    C.TELEPHONE: lambda m: bool(m.needs_phone),
    C.CHORUS: lambda m: bool(m.chorus_id),
    C.X3: lambda m: bool(m.x3_id),
}


def expected_steps(movement: Movement) -> list[dict]:
    """Étapes attendues d'après le modèle et le dossier : clé, intitulé, ordre, modèle."""
    steps = []
    templates = StepTemplate.objects.filter(kind=movement.kind, is_active=True)
    for index, template in enumerate(templates):
        base = {"template": template, "order": template.order * 1000 + index}
        if template.condition == C.LICENCE:
            for licence in _licences(movement):
                steps.append(
                    {
                        **base,
                        "key": f"t{template.pk}:l{licence.pk}",
                        "label": _fill(template.label, licence=licence.name),
                    }
                )
        elif template.condition == C.MATERIEL:
            for equipment in _equipment(movement):
                steps.append(
                    {
                        **base,
                        "key": f"t{template.pk}:e{equipment.pk}",
                        "label": _fill(template.label, materiel=_equipment_name(equipment)),
                    }
                )
        elif template.condition == C.TOUJOURS or FLAGS[template.condition](movement):
            steps.append({**base, "key": f"t{template.pk}", "label": _fill(template.label)})
    return steps


def _fill(label: str, licence: str = "", materiel: str = "") -> str:
    return label.replace("{licence}", licence).replace("{materiel}", materiel).strip()


@transaction.atomic
def sync_steps(movement: Movement, remove: bool = True) -> None:
    """Aligne la checklist sur le dossier : ajoute les étapes manquantes et, avec `remove`,
    retire celles qui ne s'appliquent plus si elles ne sont pas faites. Les étapes faites et
    ajoutées à la main restent.

    À l'ouverture d'un dossier, on ne fait qu'ajouter (`remove=False`) : un matériel rendu
    puis désaffecté dans le parc garde son étape jusqu'à ce qu'elle soit cochée."""
    expected = {step["key"]: step for step in expected_steps(movement)}
    current = {step.key: step for step in movement.steps.all()}
    for key, step in current.items():
        if remove and key not in expected and not step.is_custom and step.done_at is None:
            step.delete()
    for key, data in expected.items():
        if key not in current:
            Step.objects.create(movement=movement, **data)
        elif current[key].done_at is None and current[key].label != data["label"]:
            current[key].label = data["label"]
            current[key].save(update_fields=["label"])
    refresh_completion(movement)


def refresh_completion(movement: Movement) -> None:
    """Un dossier est terminé quand toutes ses étapes sont faites (FR-094)."""
    if movement.cancelled_at:
        return
    steps = list(movement.steps.all())
    done = bool(steps) and all(step.done_at for step in steps)
    if done and movement.completed_at is None:
        movement.completed_at = timezone.now()
    elif not done:
        movement.completed_at = None
    else:
        return
    movement.save(update_fields=["completed_at", "updated_at"])


@transaction.atomic
def declare(form, actor) -> Movement:
    from .alerts import on_declared

    movement = form.save(commit=False)
    movement.created_by = actor
    movement.save()
    form.save_m2m()
    sync_steps(movement)
    on_declared(movement)  # techniciens prévenus (FR-098)
    return movement


@transaction.atomic
def update(form) -> Movement:
    from .models import MovementAlert

    date_changed = "effective_date" in form.changed_data
    movement = form.save()
    sync_steps(movement)
    if date_changed:  # nouvelle date : le rappel ou la fin de contrat sera de nouveau signalé
        movement.alerts.exclude(kind=MovementAlert.Kind.DECLARATION).delete()
    return movement


def _check_open(movement: Movement) -> None:
    if movement.cancelled_at:
        raise ValidationError("Ce dossier est annulé.")


@transaction.atomic
def toggle_step(step: Step, actor, done: bool) -> Step:
    movement = Movement.objects.select_for_update().get(pk=step.movement_id)
    _check_open(movement)
    if done and movement.steps_locked():
        raise ValidationError(
            f"Les étapes d'un départ se font à partir de la fin du contrat "
            f"({movement.effective_date:%d/%m/%Y})."
        )
    if done and step.done_at is None:
        step.done_at, step.done_by = timezone.now(), actor
    elif not done:
        step.done_at, step.done_by = None, None
    step.save(update_fields=["done_at", "done_by"])
    if movement.assignee_id is None:  # cocher une étape, c'est prendre le dossier
        movement.assignee = actor
        movement.save(update_fields=["assignee", "updated_at"])
    refresh_completion(movement)
    return step


@transaction.atomic
def add_step(movement: Movement, label: str) -> Step:
    _check_open(movement)
    label = (label or "").strip()
    if not label:
        raise ValidationError("Indiquez l'intitulé de l'étape.")
    last = movement.steps.order_by("-order").values_list("order", flat=True).first() or 0
    step = Step.objects.create(
        movement=movement,
        key=f"perso-{uuid.uuid4().hex[:12]}",
        label=label[:255],
        order=last + 1,
    )
    refresh_completion(movement)
    return step


@transaction.atomic
def delete_step(step: Step) -> None:
    if not step.is_custom:
        raise ValidationError("Seules les étapes ajoutées à la main peuvent être retirées.")
    movement = step.movement
    _check_open(movement)
    step.delete()
    refresh_completion(movement)


def assign(movement: Movement, technician) -> None:
    movement.assignee = technician
    movement.save(update_fields=["assignee", "updated_at"])


def cancel(movement: Movement) -> None:
    if movement.cancelled_at is None:
        movement.cancelled_at = timezone.now()
        movement.save(update_fields=["cancelled_at", "updated_at"])


def open_movements():
    return Movement.objects.filter(completed_at=None, cancelled_at=None)
