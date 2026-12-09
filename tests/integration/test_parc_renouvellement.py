"""Renouvellement du parc PC et téléphones (FR-066 à FR-066d)."""

import datetime as dt
from decimal import Decimal

import httpx
import pytest
import respx
from django.urls import reverse
from django.utils import timezone

from core.graph import GRAPH_ROOT, GraphClient
from core.models import Settings
from inventory.models import Equipment, EquipmentEvent, PcProfile, PhoneType
from inventory.services.intune_sync import SELECT, sync_devices
from tests.factories import EquipmentFactory, SubsidiaryFactory

pytestmark = pytest.mark.django_db
OWN = Equipment.Ownership


# --- Étape 1 : données (FR-066, FR-066a) ---------------------------------------------


def test_referentiels_prerenseignes():
    profiles = {p.name: p for p in PcProfile.objects.all()}
    assert profiles['Standard 16"'].reference_price == Decimal("1100")
    assert profiles["MAC"].reference_price == Decimal("4000")
    assert not profiles["Pas de PC"].needs_pc
    assert PcProfile.default().name == "À vérifier"
    phones = {p.name: p for p in PhoneType.objects.all()}
    assert phones["iPhone"].reference_price == Decimal("900") and phones["iPhone"].matches("Apple")
    assert phones["Samsung"].matches("SAMSUNG") and not phones["Samsung"].matches("Apple")
    assert Settings.load().renewal_cycle_years == 3


def test_un_seul_profil_par_defaut():
    PcProfile.objects.create(name="Nouveau", is_default=True)
    assert list(PcProfile.objects.filter(is_default=True).values_list("name", flat=True)) == [
        "Nouveau"
    ]


def test_propriete_saisie_puis_intune_puis_societe():
    device = EquipmentFactory()
    assert device.effective_ownership == OWN.SOCIETE and not device.is_personal
    device.intune_owner_type = "personal"
    assert device.is_personal
    device.ownership = OWN.SOCIETE  # la saisie ITSM prime
    assert not device.is_personal


def test_date_retenue_par_defaut_mise_en_service():
    device = EquipmentFactory(purchase_date=dt.date(2022, 5, 1))
    assert device.in_service_date == device.renewal_start == dt.date(2022, 5, 1)
    device.intune_enrolled_at = timezone.make_aware(dt.datetime(2024, 2, 22, 10, 0))
    assert device.in_service_date == dt.date(2024, 2, 22) == device.renewal_start
    device.renewal_from = dt.date(2022, 1, 1)  # ré-enrôlement : date corrigée à la main
    assert device.renewal_start == dt.date(2022, 1, 1)


def test_pays_d_une_entite():
    assert SubsidiaryFactory(name="Armosa SA", country="Belgique").country == "Belgique"


class FakeCredential:
    def get_token(self, scope):
        return type("T", (), {"token": "t", "expires_on": 9_999_999_999})()


@respx.mock
def test_intune_reprend_propriete_et_imei():
    assert "managedDeviceOwnerType" in SELECT and "imei" in SELECT
    phone = {
        "id": "bbbbbbbb-0000-0000-0000-000000000001",
        "deviceName": "iPhone de Léa",
        "manufacturer": "Apple",
        "model": "iPhone 16",
        "serialNumber": "F17XYZ",
        "operatingSystem": "iOS",
        "managedDeviceOwnerType": "personal",
        "imei": "35 356591 545019 6",
    }
    respx.get(f"{GRAPH_ROOT}/deviceManagement/managedDevices").respond(json={"value": [phone]})
    client = GraphClient(credential=FakeCredential(), http=httpx.Client(), sleep=lambda s: None)
    sync_devices(client=client)
    device = Equipment.objects.get(serial_number="F17XYZ")
    assert device.intune_owner_type == "personal" and device.is_personal
    assert device.imei == "353565915450196"


def test_saisie_des_champs_de_renouvellement(technician_client):
    device = EquipmentFactory(source="intune", name="PC-ENGIS-01")
    url = reverse("inventory:equipment_detail", args=[device.pk])
    form = technician_client.get(url).context["form"]
    assert form.fields["ownership"].choices[0] == ("", "Automatique (Intune, sinon société)")
    technician_client.post(
        url,
        {
            "site": device.site.pk,
            "status": "stock",
            "ownership": "personnel",
            "renewal_from": "2022-01-01",
            "purchase_price": "1249.90",
            "imei": "351175551392454",
        },
    )
    device.refresh_from_db()
    assert device.ownership == OWN.PERSONNEL and device.renewal_from == dt.date(2022, 1, 1)
    assert device.purchase_price == Decimal("1249.90") and device.imei == "351175551392454"
    fields = set(
        EquipmentEvent.objects.filter(equipment=device).values_list("data__field", flat=True)
    )
    assert {"ownership", "renewal_from", "purchase_price", "imei"} <= fields
