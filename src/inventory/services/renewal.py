"""Renouvellement des PC et téléphones (FR-066b) : priorités par appareil et par personne, budget.

Règles reprises du fichier Excel de suivi du parc :
- année de renouvellement = année de la date retenue + cycle (paramètre unique, 3 ans) ;
- priorité : « 1 - Urgent » (année atteinte), « 2 - Année prochaine », « 3 - À compléter »
  (date manquante, ou appareil prévu mais absent), « 4 - OK » ; « — » quand rien n'est prévu ;
- une personne est évaluée sur son PC société le plus récent (les autres sont « à récupérer »)
  et sur son téléphone société le plus récent ; priorité globale = la plus urgente ;
- les appareils personnels, retirés d'Intune ou d'une personne « hors parc » sont hors calcul ;
- le budget utilise les prix de référence (profil PC, type de téléphone).
"""

from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal

from django.db.models import Prefetch
from django.utils import timezone

from core.models import Settings
from directory.models import DirectoryUser
from inventory.models import Equipment, PcProfile, PersonEquipmentPlan, PhoneType

PC_TYPES = ("PC",)
PHONE_TYPES = ("Téléphone",)

URGENT, NEXT_YEAR, TO_COMPLETE, OK = 1, 2, 3, 4
LABELS = {
    URGENT: "1 - Urgent",
    NEXT_YEAR: "2 - Année prochaine",
    TO_COMPLETE: "3 - À compléter",
    OK: "4 - OK",
    None: "—",
}
TONES = {URGENT: "danger", NEXT_YEAR: "warning", TO_COMPLETE: "muted", OK: "success", None: "plain"}


@dataclass
class DeviceRenewal:
    device: Equipment
    start: date | None
    renewal_year: int | None
    age: int | None
    priority: int


def device_renewal(device: Equipment, cycle: int, year: int) -> DeviceRenewal:
    start = device.renewal_start
    if start is None:
        return DeviceRenewal(device, None, None, None, TO_COMPLETE)
    renewal_year = start.year + cycle
    if renewal_year <= year:
        priority = URGENT
    elif renewal_year == year + 1:
        priority = NEXT_YEAR
    else:
        priority = OK
    return DeviceRenewal(device, start, renewal_year, max(0, year - start.year), priority)


@dataclass
class Slot:
    """PC ou téléphone d'une personne : appareil retenu, priorité et coût de remplacement."""

    current: DeviceRenewal | None
    priority: int | None
    cost: Decimal | None
    to_recover: list = field(default_factory=list)  # autres appareils société (« à récupérer »)

    @property
    def label(self) -> str:
        return LABELS[self.priority]

    @property
    def tone(self) -> str:
        return TONES[self.priority]


@dataclass
class PersonRenewal:
    person: DirectoryUser
    plan: PersonEquipmentPlan
    profile: PcProfile | None
    pc: Slot
    phone: Slot
    personal: list  # appareils personnels (BYOD), affichés seulement

    @property
    def priority(self) -> int | None:
        ranks = [p for p in (self.pc.priority, self.phone.priority) if p is not None]
        return min(ranks) if ranks else None

    @property
    def label(self) -> str:
        return LABELS[self.priority]

    @property
    def tone(self) -> str:
        return TONES[self.priority]

    @property
    def country(self) -> str:
        subsidiary = self.person.subsidiary
        return subsidiary.country if subsidiary else ""


def _newest_first(items: list[DeviceRenewal]) -> list[DeviceRenewal]:
    return sorted(items, key=lambda r: (r.start is None, -(r.start or date.min).toordinal()))


def _slot(devices, needed: bool | None, cost: Decimal | None) -> Slot:
    """`needed` : vrai (prévu), faux (rien de prévu → « — »), None (à vérifier)."""
    ordered = _newest_first(devices)
    current, others = (ordered[0], ordered[1:]) if ordered else (None, [])
    if needed is False:  # rien de prévu : tout appareil société est à récupérer
        return Slot(None, None, None, ordered)
    if current is None:
        return Slot(None, TO_COMPLETE, cost, [])
    return Slot(current, current.priority, cost, others)


class Context:
    """Paramètres d'un calcul : cycle, année en cours, profil par défaut, types de téléphone."""

    def __init__(self, today: date | None = None):
        self.cycle = Settings.load().renewal_cycle_years
        self.year = (today or timezone.localdate()).year
        self.default_profile = PcProfile.default()
        self.phone_types = list(PhoneType.objects.filter(is_active=True))

    def phone_cost(self, plan: PersonEquipmentPlan, phone: DeviceRenewal | None):
        phone_type = plan.phone_type
        if phone_type is None and phone is not None:
            phone_type = next(
                (t for t in self.phone_types if t.matches(phone.device.manufacturer)), None
            )
        return phone_type.reference_price if phone_type else None


def tracked_devices():
    """PC et téléphones suivis : présents (non retirés d'Intune)."""
    return Equipment.objects.filter(
        type__name__in=PC_TYPES + PHONE_TYPES, intune_removed_at__isnull=True
    ).select_related("type", "site")


def person_renewal(person: DirectoryUser, ctx: Context | None = None) -> PersonRenewal:
    ctx = ctx or Context()
    plan = getattr(person, "equipment_plan", None) or PersonEquipmentPlan(person=person)
    profile = plan.pc_profile or ctx.default_profile
    devices = getattr(person, "tracked", None)
    if devices is None:
        devices = list(tracked_devices().filter(assigned_to=person))
    company = [d for d in devices if not d.is_personal]
    pcs = [device_renewal(d, ctx.cycle, ctx.year) for d in company if d.type.name in PC_TYPES]
    phones = [device_renewal(d, ctx.cycle, ctx.year) for d in company if d.type.name in PHONE_TYPES]
    needs_pc = profile.needs_pc if profile else None
    need = plan.phone_need
    needs_phone = {"oui": True, "non": False}.get(need)
    pc = _slot(pcs, needs_pc, profile.reference_price if profile and needs_pc else None)
    phone_slot = _slot(phones, needs_phone, None)
    if needs_phone is not False:
        phone_slot.cost = ctx.phone_cost(plan, phone_slot.current)
    return PersonRenewal(
        person=person,
        plan=plan,
        profile=profile,
        pc=pc,
        phone=phone_slot,
        personal=[d for d in devices if d.is_personal],
    )


def people():
    """Personnes suivies : annuaire actif, hors personnes « hors parc »."""
    return (
        DirectoryUser.objects.filter(is_active=True)
        .exclude(equipment_plan__excluded=True)
        .select_related(
            "subsidiary", "site", "equipment_plan__pc_profile", "equipment_plan__phone_type"
        )
        .prefetch_related(Prefetch("equipment", queryset=tracked_devices(), to_attr="tracked"))
        .order_by("display_name")
    )


def rows(queryset=None, ctx: Context | None = None) -> list[PersonRenewal]:
    ctx = ctx or Context()
    return [person_renewal(p, ctx) for p in (queryset if queryset is not None else people())]


# --- Synthèse (FR-066c) -----------------------------------------------------------------

PRIORITIES = [URGENT, NEXT_YEAR, TO_COMPLETE, OK]


def _count_cost(items) -> dict:
    items = list(items)
    return {"count": len(items), "cost": sum((c or Decimal(0)) for c in items)}


def summary(data: list[PersonRenewal], ctx: Context) -> dict:
    """Compteurs, budget par priorité et profil, plan par année, répartitions."""
    pcs = [r.pc for r in data if r.pc.priority is not None]
    phones = [r.phone for r in data if r.phone.priority is not None]

    by_priority = [
        {
            "priority": p,
            "label": LABELS[p],
            "tone": TONES[p],
            "pc": _count_cost(s.cost for s in pcs if s.priority == p),
            "phone": _count_cost(s.cost for s in phones if s.priority == p),
            "people": sum(1 for r in data if r.priority == p),
        }
        for p in PRIORITIES
    ]

    profiles = {}
    for r in data:
        if r.pc.priority is None or r.profile is None:
            continue
        row = profiles.setdefault(
            r.profile.name, {"name": r.profile.name, "order": r.profile.order, "cells": {}}
        )
        cell = row["cells"].setdefault(r.pc.priority, {"count": 0, "cost": Decimal(0)})
        cell["count"] += 1
        cell["cost"] += r.pc.cost or 0
    budget = []
    for row in sorted(profiles.values(), key=lambda x: (x["order"], x["name"])):
        cells = [row["cells"].get(p, {"count": 0, "cost": Decimal(0)}) for p in PRIORITIES]
        budget.append(
            {
                "name": row["name"],
                "cells": cells,
                "count": sum(c["count"] for c in cells),
                "cost": sum(c["cost"] for c in cells),
            }
        )

    horizon = [ctx.year + i for i in range(1, 4)]
    years = [{"label": f"≤ {ctx.year} (retard)", "test": lambda y: y <= ctx.year}] + [
        {"label": str(y), "test": (lambda target: lambda y: y == target)(y)} for y in horizon
    ]

    def due(slots, test):
        return [
            s
            for s in slots
            if s.current and s.current.renewal_year and test(s.current.renewal_year)
        ]

    plan = []
    for entry in years:
        pc_part = _count_cost(s.cost for s in due(pcs, entry["test"]))
        phone_part = _count_cost(s.cost for s in due(phones, entry["test"]))
        plan.append(
            {
                "label": entry["label"],
                "pc": pc_part,
                "phone": phone_part,
                "cost": pc_part["cost"] + phone_part["cost"],
            }
        )

    def grouped(key):
        groups = {}
        for r in data:
            name = key(r) or "Non renseigné"
            g = groups.setdefault(
                name,
                {"name": name, "people": 0, "pc_urgent": 0, "phone_urgent": 0, "to_complete": 0},
            )
            g["people"] += 1
            g["pc_urgent"] += r.pc.priority == URGENT
            g["phone_urgent"] += r.phone.priority == URGENT
            g["to_complete"] += TO_COMPLETE in (r.pc.priority, r.phone.priority)
        return sorted(groups.values(), key=lambda g: (g["name"] == "Non renseigné", g["name"]))

    return {
        "by_priority": by_priority,
        "budget": budget,
        "budget_total": _count_cost(s.cost for s in pcs),
        "plan": plan,
        "by_country": grouped(lambda r: r.country),
        "by_entity": grouped(lambda r: r.person.subsidiary.name if r.person.subsidiary else ""),
        "people": len(data),
        "to_recover": sum(len(r.pc.to_recover) + len(r.phone.to_recover) for r in data),
    }


# --- Appareils non rattachés (FR-066c) ----------------------------------------------------

UNATTACHED_LABELS = {
    "stock": "Sans utilisateur (stock ?)",
    "inactive": "Compte désactivé",
    "excluded": "Compte hors parc (partagé, salle, service)",
}


def unattached(ctx: Context | None = None) -> list[dict]:
    """Appareils société sans personne suivie : stock, compte désactivé, compte hors parc."""
    ctx = ctx or Context()
    devices = tracked_devices().select_related("assigned_to__equipment_plan")
    result = []
    for device in devices.order_by("type__name", "name"):
        if device.is_personal:
            continue
        person = device.assigned_to
        if person is None:
            reason = "stock"
        elif not person.is_active:
            reason = "inactive"
        elif getattr(getattr(person, "equipment_plan", None), "excluded", False):
            reason = "excluded"
        else:
            continue
        renewal = device_renewal(device, ctx.cycle, ctx.year)
        result.append(
            {
                "reason": reason,
                "reason_label": UNATTACHED_LABELS[reason],
                "device": device,
                "renewal": renewal,
                "label": LABELS[renewal.priority],
                "tone": TONES[renewal.priority],
            }
        )
    return result
