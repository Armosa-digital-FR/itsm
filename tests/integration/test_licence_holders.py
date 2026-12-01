"""Fiche licence : postes occupés par entité, filtre et recherche (FR-064b)."""

import pytest
from django.urls import reverse

from inventory.services.licences import holders, holders_by_entity
from tests.factories import (
    DirectoryUserFactory,
    EquipmentFactory,
    LicenceFactory,
    SubsidiaryFactory,
)

pytestmark = pytest.mark.django_db


@pytest.fixture
def licence():
    elevage = SubsidiaryFactory(name="Armosa Élevage")
    pest = SubsidiaryFactory(name="Armosa Pest Control")
    licence = LicenceFactory(name="Microsoft 365 E3", seats=10)
    licence.assigned_users.add(
        DirectoryUserFactory(display_name="Camille Martin", subsidiary=elevage),
        DirectoryUserFactory(display_name="Hugo Girard", subsidiary=elevage, is_active=False),
        DirectoryUserFactory(display_name="Alex Petit", subsidiary=pest),
        DirectoryUserFactory(
            display_name="Julie Conseil", email="julie@exemple.fr", subsidiary=None, site=None
        ),
    )
    licence.assigned_equipment.add(EquipmentFactory())
    DirectoryUserFactory(subsidiary=pest)  # sans licence : jamais compté
    return licence


def test_repartition_par_entite(licence):
    people = licence.assigned_users.all()
    groups = holders_by_entity(people)
    assert [(g["label"], g["count"]) for g in groups] == [
        ("Armosa Élevage", 2),
        ("Armosa Pest Control", 1),
        ("Invités", 1),  # sans entité, toujours en dernier
    ]
    elevage, _, guests = groups
    assert [p.display_name for p in holders(people, elevage["key"])] == [
        "Camille Martin",
        "Hugo Girard",
    ]
    assert [p.display_name for p in holders(people, guests["key"])] == ["Julie Conseil"]
    assert [p.display_name for p in holders(people, search="exemple.fr")] == ["Julie Conseil"]
    assert [p.display_name for p in holders(people, elevage["key"], "hugo gir")] == ["Hugo Girard"]
    assert holders(people).count() == 4


def test_sans_personne():
    assert holders_by_entity(LicenceFactory().assigned_users.all()) == []


def test_fiche_licence(technician_client, licence):
    url = reverse("inventory:licence_detail", args=[licence.pk])
    content = technician_client.get(url).content.decode()
    assert "Ajouter une personne" in content
    assert "4 personnes sur 10 postes, plus 1 équipement." in content
    assert 'aria-current="page">Toutes<span class="tab-count">4</span>' in content
    assert "Invités" in content and "Inactif" in content  # Hugo, parti : poste à récupérer

    guests = technician_client.get(url, {"entite": "invites"})
    assert 'aria-current="page">Invités<span class="tab-count">1</span>' in guests.content.decode()
    assert [p.display_name for p in guests.context["holders"]] == ["Julie Conseil"]

    unknown = technician_client.get(url, {"entite": "999"})  # entité inconnue : tout le monde
    assert unknown.context["entity"] == "" and unknown.context["holders"].count() == 4


def test_filtre_htmx(technician_client, licence):
    url = reverse("inventory:licence_detail", args=[licence.pk])
    response = technician_client.get(url, {"q": "camille"}, headers={"HX-Request": "true"})
    content = response.content.decode()
    assert content.lstrip().startswith('<section class="card licence-holders"')
    assert "Camille Martin" in content and "Alex Petit" not in content
    assert "<form" in content and "Historique" not in content


def test_licence_sans_personne(technician_client):
    licence = LicenceFactory()
    licence.assigned_equipment.add(EquipmentFactory())
    url = reverse("inventory:licence_detail", args=[licence.pk])
    content = technician_client.get(url).content.decode()
    assert "Aucune personne pour l'instant ; 1 équipement occupe un poste." in content
