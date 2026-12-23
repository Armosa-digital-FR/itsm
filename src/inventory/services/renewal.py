"""Renouvellement des PC et téléphones (FR-066b) : priorités par appareil et par personne, budget.

Règles reprises du fichier Excel de suivi du parc :
- année de renouvellement = année de mise en service + cycle ; le cycle dépend du profil PC de
  la personne, ou du type de téléphone (3 ans par défaut) ;
- priorité : « 1 - Urgent » (année atteinte), « 2 - Année prochaine », « 3 - À compléter »
  (date manquante, ou appareil prévu mais absent), « 4 - OK » ; « — » quand rien n'est prévu ;
- une personne est évaluée sur son PC société le plus récent (les autres sont « à récupérer »)
  et sur son téléphone société le plus récent ; priorité globale = la plus urgente ;
- les appareils personnels, retirés d'Intune ou d'une personne « hors parc » sont hors calcul ;
- le budget utilise les prix de référence (profil PC, type de téléphone) ;
- un PC non rattaché peut être marqué « À vendre » (FR-066e).
"""

from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal

from django.db.models import Prefetch
from django.utils import timezone

from directory.models import DirectoryUser
from inventory.models import Equipment, PcProfile, PersonEquipmentPlan, PhoneType

PC_TYPES = ("PC",)
PHONE_TYPES = ("Téléphone",)

DEFAULT_CYCLE = 3  # sans profil ni type de téléphone connu

URGENT, NEXT_YEAR, TO_COMPLETE, OK, FOR_SALE = 1, 2, 3, 4, 5
LABELS = {
    URGENT: "1 - Urgent",
    NEXT_YEAR: "2 - Année prochaine",
    TO_COMPLETE: "3 - À compléter",
    OK: "4 - OK",
    FOR_SALE: "À vendre",
    None: "—",
}
TONES = {
    URGENT: "danger",
    NEXT_YEAR: "warning",
    TO_COMPLETE: "muted",
    OK: "success",
    FOR_SALE: "info",
    None: "plain",
}


@dataclass
class DeviceRenewal:
    device: Equipment
    start: date | None
    renewal_year: int | None
    age: int | None
    priority: int
    cycle: int = DEFAULT_CYCLE

    @property
    def label(self) -> str:
        return LABELS[self.priority]

    @property
    def tone(self) -> str:
        return TONES[self.priority]


def device_renewal(device: Equipment, cycle: int, year: int) -> DeviceRenewal:
    start = device.renewal_start
    age = max(0, year - start.year) if start else None
    renewal_year = start.year + cycle if start else None
    if device.for_sale:
        return DeviceRenewal(device, start, renewal_year, age, FOR_SALE, cycle)
    if start is None:
        return DeviceRenewal(device, None, None, None, TO_COMPLETE, cycle)
    if renewal_year <= year:
        priority = URGENT
    elif renewal_year == year + 1:
        priority = NEXT_YEAR
    else:
        priority = OK
    return DeviceRenewal(device, start, renewal_year, age, priority, cycle)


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
    """Paramètres d'un calcul : année en cours, profil par défaut, types de téléphone."""

    def __init__(self, today: date | None = None):
        self.year = (today or timezone.localdate()).year
        self.default_profile = PcProfile.default()
        self.phone_types = list(PhoneType.objects.filter(is_active=True))

    def pc_cycle(self, profile: PcProfile | None) -> int:
        profile = profile or self.default_profile
        return profile.renewal_cycle_years if profile else DEFAULT_CYCLE

    def phone_type_for(self, plan: PersonEquipmentPlan | None, device: Equipment | None):
        """Type de téléphone : celui prévu pour la personne, sinon reconnu au fabricant."""
        if plan is not None and plan.phone_type_id:
            return plan.phone_type
        if device is not None:
            return next((t for t in self.phone_types if t.matches(device.manufacturer)), None)
        return None

    def phone_cycle(self, phone_type: PhoneType | None) -> int:
        return phone_type.renewal_cycle_years if phone_type else DEFAULT_CYCLE

    def device_cycle(self, device: Equipment, plan: PersonEquipmentPlan | None = None) -> int:
        """Cycle d'un appareil : profil PC de la personne, ou type de téléphone."""
        if device.type.name in PHONE_TYPES:
            return self.phone_cycle(self.phone_type_for(plan, device))
        return self.pc_cycle(plan.pc_profile if plan is not None else None)

    def renewal(self, device: Equipment, plan: PersonEquipmentPlan | None = None):
        return device_renewal(device, self.device_cycle(device, plan), self.year)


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
    pcs = [ctx.renewal(d, plan) for d in company if d.type.name in PC_TYPES]
    phones = [ctx.renewal(d, plan) for d in company if d.type.name in PHONE_TYPES]
    needs_pc = profile.needs_pc if profile else None
    needs_phone = {"oui": True, "non": False}.get(plan.phone_need)
    pc = _slot(pcs, needs_pc, profile.reference_price if profile and needs_pc else None)
    phone_slot = _slot(phones, needs_phone, None)
    if needs_phone is not False:
        current = phone_slot.current.device if phone_slot.current else None
        phone_type = ctx.phone_type_for(plan, current)
        phone_slot.cost = phone_type.reference_price if phone_type else None
    return PersonRenewal(
        person=person,
        plan=plan,
        profile=profile,
        pc=pc,
        phone=phone_slot,
        personal=[d for d in devices if d.is_personal],
    )


def is_employee(person: DirectoryUser) -> bool:
    """Un salarié a une fonction et un e-mail dans l'annuaire ; les comptes d'administration
    et de service (sans fonction) ne sont pas suivis."""
    return bool(person.job_title.strip() and person.email.strip())


def people():
    """Personnes suivies : salariés actifs de l'annuaire (fonction et e-mail renseignés), hors
    personnes « hors parc »."""
    return (
        DirectoryUser.objects.filter(is_active=True)
        .exclude(job_title__regex=r"^\s*$")
        .exclude(email__regex=r"^\s*$")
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
        "for_sale": tracked_devices().filter(type__name__in=PC_TYPES, for_sale=True).count(),
    }


# --- Appareils non rattachés (FR-066c) ----------------------------------------------------

UNATTACHED_LABELS = {
    "stock": "Sans utilisateur (stock ?)",
    "inactive": "Compte désactivé",
    "excluded": "Compte hors parc (partagé, salle, service)",
    "not_employee": "Compte sans fonction (administration, service)",
}


def unattached_reason(device: Equipment) -> str | None:
    """Pourquoi un appareil société n'est rattaché à aucune personne suivie (None : rattaché)."""
    if device.is_personal:
        return None
    person = device.assigned_to
    if person is None:
        return "stock"
    if not person.is_active:
        return "inactive"
    if getattr(getattr(person, "equipment_plan", None), "excluded", False):
        return "excluded"
    if not is_employee(person):
        return "not_employee"
    return None


def can_be_sold(device: Equipment) -> bool:
    """« À vendre » : réservé aux PC non rattachés (FR-066e)."""
    return device.type.name in PC_TYPES and unattached_reason(device) is not None


def unattached(ctx: Context | None = None) -> list[dict]:
    """Appareils société sans personne suivie : stock, compte désactivé, compte hors parc ou
    sans fonction."""
    ctx = ctx or Context()
    devices = tracked_devices().select_related("assigned_to__equipment_plan")
    result = []
    for device in devices.order_by("type__name", "name"):
        reason = unattached_reason(device)
        if reason is None:
            continue
        renewal = ctx.renewal(device)
        result.append(
            {
                "reason": reason,
                "reason_label": UNATTACHED_LABELS[reason],
                "device": device,
                "renewal": renewal,
                "label": renewal.label,
                "tone": renewal.tone,
                "can_sell": device.type.name in PC_TYPES,
            }
        )
    return result
