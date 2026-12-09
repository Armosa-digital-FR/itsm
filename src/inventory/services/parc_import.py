"""Import unique du fichier Excel de suivi du parc (FR-066d).

Deux temps : `read_workbook` + `analyze` produisent un aperçu sans rien écrire (rapprochements,
anomalies, actions prévues, sérialisables pour la session) ; `apply` enregistre les actions.

Repris : équipement prévu de chaque personne (profil PC, besoin et type de téléphone,
remarques), année de mise en route des PC et téléphones (devient la « date de mise en
service » quand elle diffère de celle d'Intune), comptes partagés ou de service (« hors
parc »), pays des entités. Les appareils introuvables dans l'ITSM sont seulement signalés.
"""

import re
import unicodedata
from collections import Counter, defaultdict
from datetime import date

import openpyxl
from django.db import transaction
from django.db.models import Q

from core import audit
from directory.models import DirectoryUser, Subsidiary
from inventory.models import (
    Equipment,
    EquipmentEvent,
    PcProfile,
    PersonEquipmentPlan,
    PhoneType,
    normalize_serial,
)
from inventory.services.equipment import record_event

SHEET_PEOPLE = "Parc par utilisateur"
SHEET_UNATTACHED = "Appareils non rattachés"
SHARED_STATUS = "compte partage / de service"

# Champ → en-têtes acceptés (comparés sans accents, casse ni tirets typographiques).
COLUMNS = {
    "email": ["E-mail", "Email", "Mail", "Adresse e-mail", "Adresse mail", "UPN"],
    "country": ["Pays"],
    "entity": ["Entité"],
    "last": ["Nom"],
    "first": ["Prénom"],
    "profile": ["Profil PC"],
    "pc_model": ["PC – Modèle"],
    "pc_serial": ["PC – N° de série"],
    "pc_year": ["PC – Année mise en route"],
    "phone_need": ["Besoin téléphone"],
    "phone_model": ["Tél. – Modèle"],
    "phone_id": ["Tél. – IMEI / N° série"],
    "phone_year": ["Tél. – Année mise en route"],
    "phone_type": ["Type"],
    "notes": ["Remarques"],
    "entra": ["Compte Entra / AD"],
}
REQUIRED = ("last", "first", "profile")
PHONE_NEEDS = {"oui": "oui", "non": "non", "a verifier": "a_verifier"}


class ImportFileError(ValueError):
    """Fichier illisible ou sans l'onglet attendu."""


def fold(value) -> str:
    text = unicodedata.normalize("NFKD", str(value or ""))
    text = "".join(c for c in text if not unicodedata.combining(c))
    text = text.replace("–", "-").replace("—", "-").replace("’", "'")
    return re.sub(r"\s+", " ", text).strip().casefold()


def _text(value) -> str:
    if value is None:
        return ""
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    return str(value).strip()


def _year(value) -> int | None:
    text = _text(value)
    if hasattr(value, "year"):
        return value.year
    return int(text) if text.isdigit() and 1990 < int(text) < 2100 else None


def _headers(row) -> dict[str, int]:
    found = {}
    folded = [fold(h) for h in row]
    for name, accepted in COLUMNS.items():
        for label in accepted:
            if fold(label) in folded:
                found[name] = folded.index(fold(label))
                break
    return found


def read_workbook(file) -> dict:
    """Lit les onglets utiles (valeurs calculées) ; aucune écriture."""
    try:
        workbook = openpyxl.load_workbook(file, read_only=True, data_only=True)
    except Exception as exc:  # fichier corrompu, mauvais format
        raise ImportFileError("Fichier illisible : envoyez le classeur Excel (.xlsx).") from exc
    sheets = {fold(ws.title): ws for ws in workbook.worksheets}
    sheet = sheets.get(fold(SHEET_PEOPLE))
    if sheet is None:
        raise ImportFileError(f"Onglet « {SHEET_PEOPLE} » introuvable dans le fichier.")
    rows = sheet.iter_rows(values_only=True)
    columns = _headers(next(rows, ()) or ())
    missing = [COLUMNS[name][0] for name in REQUIRED if name not in columns]
    if missing:
        raise ImportFileError(f"Colonnes introuvables : {', '.join(missing)}.")
    people = []
    for line, row in enumerate(rows, start=2):
        values = {name: row[index] if index < len(row) else None for name, index in columns.items()}
        record = {name: _text(value) for name, value in values.items()}
        record["pc_year"] = _year(values.get("pc_year"))
        record["phone_year"] = _year(values.get("phone_year"))
        record["line"] = line
        if record.get("last") or record.get("email"):
            people.append(record)

    shared = []
    other = sheets.get(fold(SHEET_UNATTACHED))
    if other is not None:
        rows = other.iter_rows(values_only=True)
        header = [fold(h) for h in next(rows, ()) or ()]
        if "statut" in header and "upn" in header:
            status, upn = header.index("statut"), header.index("upn")
            for row in rows:
                if fold(row[status] if status < len(row) else "") == SHARED_STATUS:
                    value = _text(row[upn] if upn < len(row) else "")
                    if value and value not in shared:
                        shared.append(value)
    return {"people": people, "shared": shared, "has_email": "email" in columns}


class _Directory:
    """Index de l'annuaire pour le rapprochement (e-mail, UPN, puis nom unique)."""

    def __init__(self):
        self.by_email = {}
        self.by_name = defaultdict(list)
        for person in DirectoryUser.objects.filter(is_active=True):
            for key in (person.email, person.upn):
                if key:
                    self.by_email[key.lower()] = person
            for name in {
                fold(f"{person.surname} {person.given_name}"),
                fold(f"{person.given_name} {person.surname}"),
                fold(person.display_name),
            }:
                if name.strip() and person not in self.by_name[name]:
                    self.by_name[name].append(person)

    def find(self, email: str, last: str, first: str):
        if email and (person := self.by_email.get(email.lower())):
            return person, "email"
        matches = self.by_name.get(fold(f"{last} {first}"), [])
        if len(matches) == 1:
            return matches[0], "nom"
        return None, "homonymes" if matches else ""


def _device(identifier: str, devices: dict):
    if not identifier:
        return None
    return devices.get(normalize_serial(identifier)) or devices.get(
        "imei:" + re.sub(r"\s+", "", identifier)
    )


def analyze(data: dict) -> dict:
    """Aperçu : rapprochements, anomalies et actions prévues (sérialisable, sans écriture)."""
    directory = _Directory()
    profiles = {fold(p.name): p for p in PcProfile.objects.all()}
    phone_types = {fold(p.name): p for p in PhoneType.objects.all()}
    devices = {}
    for device in Equipment.objects.select_related("assigned_to", "type"):
        if device.serial_number:
            devices[device.serial_number] = device
        if device.imei:
            devices["imei:" + device.imei] = device
    subsidiaries = {fold(s.name): s for s in Subsidiary.objects.all()}

    issues = defaultdict(list)
    plans, dated, seen = [], [], set()
    counts = Counter()
    countries = defaultdict(Counter)

    for row in data["people"]:
        name = f"{row.get('first', '')} {row.get('last', '')}".strip()
        counts["rows"] += 1
        entity = subsidiaries.get(fold(row.get("entity")))
        if row.get("entity") and entity is None:
            issues["entities"].append(row.get("entity"))
        if entity is not None and row.get("country"):
            countries[entity.pk][row["country"]] += 1

        person, method = directory.find(
            row.get("email", ""), row.get("last", ""), row.get("first", "")
        )
        if person is None:
            no_account = fold(row.get("entra")) == "introuvable"
            key = "no_account" if no_account else "unmatched"
            detail = "homonymes dans l'annuaire" if method == "homonymes" else row.get("email", "")
            issues[key].append({"line": row["line"], "name": name, "detail": detail})
            continue
        if person.pk in seen:
            issues["duplicates"].append({"line": row["line"], "name": name, "detail": ""})
            continue
        seen.add(person.pk)
        counts[f"by_{method}"] += 1
        if method == "nom":
            issues["by_name"].append({"line": row["line"], "name": name, "detail": str(person)})

        profile = profiles.get(fold(row.get("profile")))
        if row.get("profile") and profile is None:
            issues["unknown_values"].append(
                {"line": row["line"], "name": name, "detail": f"profil « {row['profile']} »"}
            )
        need = PHONE_NEEDS.get(fold(row.get("phone_need")))
        phone_type = phone_types.get(fold(row.get("phone_type")))
        if row.get("phone_type") and phone_type is None:
            issues["unknown_values"].append(
                {"line": row["line"], "name": name, "detail": f"téléphone « {row['phone_type']} »"}
            )
        plans.append(
            {
                "person": person.pk,
                "pc_profile": profile.pk if profile else None,
                "phone_need": need,
                "phone_type": phone_type.pk if phone_type else None,
                "notes": row.get("notes", ""),
            }
        )

        for slot, identifier, year, model in (
            ("PC", row.get("pc_serial"), row.get("pc_year"), row.get("pc_model")),
            ("Téléphone", row.get("phone_id"), row.get("phone_year"), row.get("phone_model")),
        ):
            if not identifier:
                continue
            device = _device(identifier, devices)
            if device is None:
                counts["devices_missing"] += 1
                issues["devices"].append(
                    {
                        "line": row["line"],
                        "name": name,
                        "detail": f"{slot} {model} · {identifier}".strip(),
                    }
                )
                continue
            counts["devices_found"] += 1
            if device.assigned_to_id != person.pk:
                holder = device.assigned_to or "personne"
                issues["holders"].append(
                    {
                        "line": row["line"],
                        "name": name,
                        "detail": f"{device.name} est affecté à {holder} dans l'ITSM",
                    }
                )
            known = device.default_service_date
            if (
                year
                and (known is None or known.year != year)
                and (device.renewal_from is None or device.renewal_from.year != year)
            ):
                dated.append({"device": device.pk, "renewal_from": date(year, 1, 1).isoformat()})

    excluded = []
    for upn in data["shared"]:
        person = directory.by_email.get(upn.lower())
        if person is not None and person.pk not in seen:
            excluded.append(person.pk)
    counts["plans"] = len(plans)
    counts["dated"] = len(dated)
    counts["excluded"] = len(excluded)
    country_updates = [
        {"subsidiary": pk, "country": votes.most_common(1)[0][0]} for pk, votes in countries.items()
    ]
    counts["countries"] = len(country_updates)
    issues["entities"] = sorted(set(issues["entities"]))
    return {
        "counts": dict(counts),
        "issues": {key: value for key, value in issues.items() if value},
        "has_email": data["has_email"],
        "actions": {
            "plans": plans,
            "dated": dated,
            "excluded": excluded,
            "countries": country_updates,
        },
    }


@transaction.atomic
def apply(report: dict, actor) -> dict:
    """Enregistre les actions d'un aperçu ; relançable (mise à jour, jamais de doublon)."""
    actions = report["actions"]
    for item in actions["plans"]:
        plan, _ = PersonEquipmentPlan.objects.get_or_create(person_id=item["person"])
        if item["pc_profile"]:
            plan.pc_profile_id = item["pc_profile"]
        if item["phone_need"]:
            plan.phone_need = item["phone_need"]
        if item["phone_type"]:
            plan.phone_type_id = item["phone_type"]
        plan.notes = item["notes"]
        plan.excluded = False
        plan.save()
    for item in actions["dated"]:
        device = Equipment.objects.filter(pk=item["device"]).first()
        if device is None:
            continue
        value = date.fromisoformat(item["renewal_from"])
        record_event(
            device,
            EquipmentEvent.Kind.MODIFICATION,
            actor,
            device.renewal_from.isoformat() if device.renewal_from else "",
            value.isoformat(),
            field="renewal_from",
            source="import",
        )
        device.renewal_from = value
        device.save(update_fields=["renewal_from", "updated_at"])
    for pk in actions["excluded"]:
        PersonEquipmentPlan.objects.update_or_create(person_id=pk, defaults={"excluded": True})
    for item in actions["countries"]:
        Subsidiary.objects.filter(pk=item["subsidiary"]).filter(
            Q(country="") | ~Q(country=item["country"])
        ).update(country=item["country"])
    audit.record(actor, "parc.import", ("inventory.PersonEquipmentPlan", ""), report["counts"])
    return report["counts"]
