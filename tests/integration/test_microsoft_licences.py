"""Synchronisation des licences Microsoft 365 depuis Graph (FR-064a)."""

import uuid

import httpx
import pytest
import respx
from django.urls import reverse

from core.graph import GRAPH_ROOT, GraphClient
from directory.models import SyncRun
from inventory.models import Licence
from inventory.services.microsoft_licences import PERMISSION_HINT, sync_licences
from tests.factories import DirectoryUserFactory, EquipmentFactory

pytestmark = pytest.mark.django_db

E3 = "05e9a617-0261-4cee-bb44-138d3ef5d965"
VISIO = "c5928f49-12ba-48f7-ada3-0d743a3601d5"
FREE = "a403ebcc-fae0-4ca2-8c8c-7a907fd6c235"
TENANT_WIDE = "b05e124f-c7cc-45a0-a6aa-8cf78c946968"
CAMILLE = "11111111-1111-1111-1111-111111111111"
HUGO = "22222222-2222-2222-2222-222222222222"
GUEST = "99999999-9999-9999-9999-999999999999"


class FakeCredential:
    def get_token(self, scope):
        return type("T", (), {"token": "t", "expires_on": 9_999_999_999})()


@pytest.fixture
def graph():
    return GraphClient(credential=FakeCredential(), http=httpx.Client(), sleep=lambda s: None)


@pytest.fixture
def people(db):
    return {
        "camille": DirectoryUserFactory(entra_id=uuid.UUID(CAMILLE)),
        "hugo": DirectoryUserFactory(entra_id=uuid.UUID(HUGO), is_active=False),  # parti
    }


def sku(sku_id, part, enabled, warning=0, applies="User"):
    return {
        "skuId": sku_id,
        "skuPartNumber": part,
        "appliesTo": applies,
        "prepaidUnits": {"enabled": enabled, "warning": warning, "suspended": 0},
        "consumedUnits": 0,
    }


def user(user_id, *skus):
    return {"id": user_id, "assignedLicenses": [{"skuId": s, "disabledPlans": []} for s in skus]}


def mock_graph(skus, users):
    respx.get(f"{GRAPH_ROOT}/subscribedSkus").respond(json={"value": skus})
    second = f"{GRAPH_ROOT}/users?$skiptoken=p2"
    respx.get(f"{GRAPH_ROOT}/users", params={"$skiptoken": "p2"}).respond(json={"value": users[1:]})
    respx.get(f"{GRAPH_ROOT}/users", params={"$select": "id,assignedLicenses"}).respond(
        json={"value": users[:1], "@odata.nextLink": second}
    )


@respx.mock
def test_premiere_synchronisation(graph, people):
    mock_graph(
        [
            sku(E3, "SPE_E3", 25, warning=2),
            sku(VISIO, "VISIOCLIENT", 3),
            sku(FREE, "CONTOSO_CUSTOM_SKU", 10000),
            sku(TENANT_WIDE, "AAD_BASIC", 1, applies="Company"),  # pas par personne : ignoré
        ],
        [user(CAMILLE, E3, VISIO), user(HUGO, E3), user(GUEST, E3)],
    )
    run = sync_licences(graph)
    assert run.status == SyncRun.STATUS_SUCCESS, run.error
    assert (run.created, run.updated, run.deactivated, run.skipped) == (3, 0, 0, 1)

    e3 = Licence.objects.get(microsoft_sku_id=uuid.UUID(E3))
    assert (e3.name, e3.vendor, e3.seats, e3.microsoft_part_number) == (
        "Microsoft 365 E3",
        "Microsoft",
        27,  # postes actifs + en période de grâce
        "SPE_E3",
    )
    assert set(e3.assigned_users.all()) == {people["camille"], people["hugo"]}
    assert e3.events.get().new_value == "Microsoft 365 E3 · Microsoft 365"
    assert Licence.objects.get(microsoft_sku_id=uuid.UUID(FREE)).name == "CONTOSO_CUSTOM_SKU"
    assert not Licence.objects.filter(microsoft_sku_id=uuid.UUID(TENANT_WIDE)).exists()


@respx.mock
def test_mise_a_jour_et_retrait(graph, people):
    manual = Licence.objects.create(name="Adobe Acrobat", vendor="Adobe", seats=5)
    mock_graph([sku(E3, "SPE_E3", 25), sku(VISIO, "VISIOCLIENT", 3)], [user(CAMILLE, E3, VISIO)])
    sync_licences(graph)
    e3 = Licence.objects.get(microsoft_sku_id=uuid.UUID(E3))
    # Modifications locales conservées : nom, expiration, équipements, notes.
    laptop = EquipmentFactory()
    e3.name, e3.notes = "M365 E3 (contrat CSP)", "Renouvellement en mars"
    e3.save()
    e3.assigned_equipment.add(laptop)

    respx.reset()
    mock_graph([sku(E3, "SPE_E3", 30)], [user(CAMILLE), user(HUGO, E3)])  # Visio résilié
    run = sync_licences(graph)
    assert (run.created, run.updated, run.deactivated) == (0, 1, 1)
    e3.refresh_from_db()
    assert e3.seats == 30 and list(e3.assigned_users.all()) == [people["hugo"]]
    assert e3.name == "M365 E3 (contrat CSP)" and e3.notes == "Renouvellement en mars"
    assert list(e3.assigned_equipment.all()) == [laptop]
    assert not Licence.objects.filter(microsoft_sku_id=uuid.UUID(VISIO)).exists()
    manual.refresh_from_db()  # une licence saisie à la main n'est jamais touchée
    assert manual.seats == 5

    respx.reset()
    mock_graph([sku(E3, "SPE_E3", 30)], [user(CAMILLE), user(HUGO, E3)])
    assert sync_licences(graph).updated == 0  # rien n'a changé


@respx.mock
def test_autorisation_manquante(graph, people):
    respx.get(f"{GRAPH_ROOT}/subscribedSkus").respond(403, json={"error": {"code": "Forbidden"}})
    Licence.objects.create(name="M365", seats=1, microsoft_sku_id=uuid.UUID(E3))
    run = sync_licences(graph)
    assert run.status == SyncRun.STATUS_FAILED and run.error == PERMISSION_HINT
    assert Licence.objects.filter(microsoft_sku_id=uuid.UUID(E3)).exists()  # rien supprimé


@respx.mock
def test_echec_en_cours_de_route_sans_effet(graph, people):
    respx.get(f"{GRAPH_ROOT}/subscribedSkus").respond(json={"value": [sku(E3, "SPE_E3", 5)]})
    respx.get(f"{GRAPH_ROOT}/users").respond(500)
    run = sync_licences(graph)
    assert run.status == SyncRun.STATUS_FAILED and not Licence.objects.exists()


@respx.mock
def test_fiche_licence_synchronisee(technician_client, graph, people):
    mock_graph([sku(E3, "SPE_E3", 25)], [user(CAMILLE, E3)])
    sync_licences(graph)
    e3 = Licence.objects.get()
    url = reverse("inventory:licence_detail", args=[e3.pk])
    content = technician_client.get(url).content.decode()
    assert "Microsoft 365 · SPE_E3" in content
    assert "les attributions se gèrent dans Entra" in content
    listing = technician_client.get(reverse("inventory:licence_list")).content.decode()
    assert 'tag-info" title="Postes et personnes synchronisés' in listing

    # Postes et personnes ignorés s'ils sont envoyés ; expiration et notes enregistrées.
    response = technician_client.post(
        url,
        {
            "name": "Microsoft 365 E3",
            "vendor": "Autre",
            "seats": 999,
            "expires_at": "2027-03-31",
            "notes": "Contrat CSP",
            "assigned_users": [],
        },
    )
    assert response.status_code == 302
    e3.refresh_from_db()
    assert (e3.vendor, e3.seats, e3.notes) == ("Microsoft", 25, "Contrat CSP")
    assert str(e3.expires_at) == "2027-03-31"
    assert list(e3.assigned_users.all()) == [people["camille"]]
