"""Formulaire licence : choix des personnes avec recherche (FR-064c)."""

import pytest
from django.urls import reverse

from inventory.forms import LicenceForm
from tests.factories import (
    DirectoryUserFactory,
    EquipmentFactory,
    LicenceFactory,
    SubsidiaryFactory,
)

pytestmark = pytest.mark.django_db


def test_options_portent_le_detail_de_recherche():
    DirectoryUserFactory(
        display_name="Camille Martin",
        email="camille@armosa.test",
        subsidiary=SubsidiaryFactory(name="Armosa Élevage"),
    )
    DirectoryUserFactory(display_name="Julie Conseil", email="julie@exemple.fr", subsidiary=None)
    EquipmentFactory(name="PC-042", serial_number="SN42")
    html = str(LicenceForm())
    assert 'data-multi-pick=""' in html and 'data-placeholder="Nom ou e-mail…"' in html
    assert 'data-detail="camille@armosa.test · Armosa Élevage"' in html
    assert 'data-detail="julie@exemple.fr · Invités"' in html
    assert 'data-detail="Écran · SN42"' in html


def test_personne_partie_conservee(technician_client):
    """Un compte désactivé qui occupe un poste reste proposé : enregistrer ne le retire pas."""
    present = DirectoryUserFactory()
    gone = DirectoryUserFactory(email="parti@armosa.test", is_active=False)
    DirectoryUserFactory(is_active=False)  # parti, sans poste : pas proposé
    licence = LicenceFactory(name="Claude", seats=5)
    licence.assigned_users.add(present, gone)

    form = LicenceForm(instance=licence)
    assert set(form.fields["assigned_users"].queryset.filter(is_active=False)) == {gone}
    assert 'data-detail="parti@armosa.test · ' in str(form["assigned_users"])
    assert "· inactif" in str(form["assigned_users"])

    response = technician_client.post(
        reverse("inventory:licence_detail", args=[licence.pk]),
        {"name": "Claude", "seats": 5, "assigned_users": [present.pk, gone.pk]},
    )
    assert response.status_code == 302
    assert set(licence.assigned_users.all()) == {present, gone}
