"""Synchronisation des licences Microsoft 365 depuis Graph (FR-064a).

Lecture seule (FR-004). À chaque exécution :
- `GET /subscribedSkus` : produits souscrits par le tenant et postes achetés
  (autorisation `Organization.Read.All`) ;
- `GET /users?$select=id,assignedLicenses` : licences attribuées à chaque personne
  (`User.Read.All`, déjà utilisée par la synchronisation de l'annuaire).

Une licence par produit destiné aux utilisateurs. Le tenant fait foi pour le nombre de postes et
les personnes ; le nom (repris à la création seulement), l'expiration, l'entité, les
équipements et les notes restent modifiables dans l'ITSM. Un produit qui n'est plus souscrit est
supprimé, mais seulement après une synchronisation complète réussie.
"""

import logging
import uuid

from django.db import transaction
from django.utils import timezone

from core.graph import GraphClient, GraphPermissionError, get_client
from directory.models import DirectoryUser, SyncRun
from inventory.models import Licence
from inventory.services.equipment import record_event

logger = logging.getLogger(__name__)

VENDOR = "Microsoft"
PERMISSION_HINT = (
    "Graph a refusé l'accès : ajoutez l'autorisation d'application Organization.Read.All "
    "(lecture seule) à l'application ITSM dans Entra, puis accordez le consentement administrateur."
)

# Noms commerciaux des produits courants ; les autres gardent leur référence (skuPartNumber).
PRODUCT_NAMES = {
    "O365_BUSINESS_ESSENTIALS": "Microsoft 365 Business Basic",
    "O365_BUSINESS_PREMIUM": "Microsoft 365 Business Standard",
    "SPB": "Microsoft 365 Business Premium",
    "O365_BUSINESS": "Microsoft 365 Apps for business",
    "OFFICESUBSCRIPTION": "Microsoft 365 Apps for enterprise",
    "SPE_E3": "Microsoft 365 E3",
    "SPE_E5": "Microsoft 365 E5",
    "SPE_F1": "Microsoft 365 F3",
    "STANDARDPACK": "Office 365 E1",
    "ENTERPRISEPACK": "Office 365 E3",
    "ENTERPRISEPREMIUM": "Office 365 E5",
    "DESKLESSPACK": "Office 365 F3",
    "EXCHANGESTANDARD": "Exchange Online (Plan 1)",
    "EXCHANGEENTERPRISE": "Exchange Online (Plan 2)",
    "EXCHANGEDESKLESS": "Exchange Online Kiosk",
    "EXCHANGEARCHIVE_ADDON": "Exchange Online Archiving",
    "EMS": "Enterprise Mobility + Security E3",
    "EMSPREMIUM": "Enterprise Mobility + Security E5",
    "AAD_PREMIUM": "Microsoft Entra ID P1",
    "AAD_PREMIUM_P2": "Microsoft Entra ID P2",
    "INTUNE_A": "Microsoft Intune Plan 1",
    "ATP_ENTERPRISE": "Microsoft Defender for Office 365 (Plan 1)",
    "THREAT_INTELLIGENCE": "Microsoft Defender for Office 365 (Plan 2)",
    "DEFENDER_ENDPOINT_P1": "Microsoft Defender for Endpoint P1",
    "WIN_DEF_ATP": "Microsoft Defender for Endpoint P2",
    "WIN10_VDA_E3": "Windows Enterprise E3",
    "POWER_BI_STANDARD": "Power BI (gratuit)",
    "POWER_BI_PRO": "Power BI Pro",
    "PBI_PREMIUM_PER_USER": "Power BI Premium par utilisateur",
    "FLOW_FREE": "Power Automate (gratuit)",
    "POWERAPPS_VIRAL": "Power Apps (essai)",
    "POWERAPPS_DEV": "Power Apps Developer",
    "PROJECT_P1": "Project Plan 1",
    "PROJECTPROFESSIONAL": "Project Plan 3",
    "PROJECTPREMIUM": "Project Plan 5",
    "VISIO_PLAN1_DEPT": "Visio Plan 1",
    "VISIOCLIENT": "Visio Plan 2",
    "MCOEV": "Microsoft Teams Phone Standard",
    "MCOMEETADV": "Microsoft 365 Audio Conferencing",
    "MCOPSTN1": "Forfait d'appels nationaux",
    "PHONESYSTEM_VIRTUALUSER": "Teams Phone Resource Account",
    "TEAMS_EXPLORATORY": "Microsoft Teams Exploratory",
    "Microsoft_Teams_Premium": "Microsoft Teams Premium",
    "Microsoft_Teams_Rooms_Pro": "Microsoft Teams Rooms Pro",
    "Microsoft_365_Copilot": "Microsoft 365 Copilot",
    "STREAM": "Microsoft Stream",
    "RIGHTSMANAGEMENT": "Azure Information Protection P1",
    "MICROSOFT_BUSINESS_CENTER": "Microsoft Business Center",
}


def product_name(part_number: str) -> str:
    return PRODUCT_NAMES.get(part_number, part_number)[:255]


def _seats(sku: dict) -> int:
    units = sku.get("prepaidUnits") or {}
    return max(int(units.get("enabled") or 0) + int(units.get("warning") or 0), 0)


def sync_licences(client: GraphClient | None = None) -> SyncRun:
    run = SyncRun.objects.create(kind=SyncRun.KIND_LICENCES)
    try:
        client = client or get_client()
        skus = {
            uuid.UUID(sku["skuId"]): sku
            for page in client.get_paged("/subscribedSkus")
            for sku in page.get("value", [])
            if sku.get("appliesTo", "User") == "User" and sku.get("skuId")
        }
        holders: dict[uuid.UUID, set[str]] = {sku_id: set() for sku_id in skus}
        params = {"$select": "id,assignedLicenses", "$top": "999"}
        for page in client.get_paged("/users", params):
            for user in page.get("value", []):
                for assigned in user.get("assignedLicenses") or []:
                    sku_id = assigned.get("skuId")
                    if sku_id and uuid.UUID(sku_id) in holders:
                        holders[uuid.UUID(sku_id)].add(user["id"])
        with transaction.atomic():  # tout ou rien : jamais d'état à moitié synchronisé
            _apply(skus, holders, run)
        run.status = SyncRun.STATUS_SUCCESS
    except GraphPermissionError as exc:
        logger.warning("licences Microsoft : accès refusé", extra={"status": exc.status})
        run.status = SyncRun.STATUS_FAILED
        run.error = PERMISSION_HINT
    except Exception as exc:
        logger.exception("échec de la synchronisation des licences Microsoft")
        run.status = SyncRun.STATUS_FAILED
        run.error = f"{type(exc).__name__}: {exc}"[:2000]
    run.finished_at = timezone.now()
    run.save()
    return run


def _apply(skus: dict, holders: dict, run: SyncRun) -> None:
    people = {
        str(entra_id): pk
        for entra_id, pk in DirectoryUser.objects.filter(
            entra_id__in=[i for ids in holders.values() for i in ids]
        ).values_list("entra_id", "pk")
    }
    unknown = set()
    for sku_id, sku in skus.items():
        part_number = sku.get("skuPartNumber") or str(sku_id)
        licence = Licence.objects.filter(microsoft_sku_id=sku_id).first()
        created = licence is None
        if created:
            licence = Licence(
                microsoft_sku_id=sku_id, name=product_name(part_number), vendor=VENDOR
            )
        before = (licence.seats, licence.microsoft_part_number)
        licence.seats = _seats(sku)
        licence.microsoft_part_number = part_number[:100]
        if created or before != (licence.seats, licence.microsoft_part_number):
            licence.save()
        wanted = {people[i] for i in holders[sku_id] if i in people}
        unknown |= {i for i in holders[sku_id] if i not in people}
        current = set(licence.assigned_users.values_list("pk", flat=True))
        if wanted != current:
            licence.assigned_users.set(wanted)
        if created:
            record_event(licence, "creation", None, "", f"{licence.name} · Microsoft 365")
            run.created += 1
        elif wanted != current or before != (licence.seats, licence.microsoft_part_number):
            run.updated += 1
    gone = Licence.objects.filter(microsoft_sku_id__isnull=False).exclude(
        microsoft_sku_id__in=list(skus)
    )
    run.deactivated += gone.count()
    gone.delete()
    run.skipped = len(unknown)  # personnes licenciées absentes de l'annuaire synchronisé
