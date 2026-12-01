"""Licence : personnes ajoutées et retirées depuis le tableau, en direct (FR-064c)."""

import pytest
from django.urls import reverse

from inventory.forms import LicenceForm
from inventory.models import Licence
from tests.factories import (
    DirectoryUserFactory,
    EquipmentFactory,
    LicenceFactory,
    SubsidiaryFactory,
)

pytestmark = pytest.mark.django_db
HTMX = {"HX-Request": "true"}


@pytest.fixture
def camille():
    return DirectoryUserFactory(
        display_name="Camille Martin",
        email="camille@armosa.test",
        subsidiary=SubsidiaryFactory(name="Armosa Élevage"),
    )


@pytest.fixture
def julie():
    return DirectoryUserFactory(
        display_name="Julie Conseil", email="julie@exemple.fr", subsidiary=None, site=None
    )


def test_formulaire_sans_personnes():
    """Les personnes se gèrent dans le tableau ; les équipements restent dans le formulaire."""
    EquipmentFactory(name="PC-042", serial_number="SN42")
    form = LicenceForm()
    assert "assigned_users" not in form.fields
    assert 'data-detail="Écran · SN42"' in str(form["assigned_equipment"])


def test_enregistrer_la_fiche_ne_touche_pas_aux_personnes(technician_client, camille):
    gone = DirectoryUserFactory(is_active=False)
    licence = LicenceFactory(name="Claude", seats=5)
    licence.assigned_users.add(camille, gone)
    response = technician_client.post(
        reverse("inventory:licence_detail", args=[licence.pk]), {"name": "Claude", "seats": 6}
    )
    assert response.status_code == 302
    assert set(licence.assigned_users.all()) == {camille, gone}


def test_ajout_et_retrait_en_direct(technician_client, camille, julie):
    licence = LicenceFactory(name="Claude", seats=1)
    url = reverse("inventory:licence_people", args=[licence.pk])

    response = technician_client.post(url, {"action": "add", "person": camille.pk}, headers=HTMX)
    content = response.content.decode()
    assert response.status_code == 200 and list(licence.assigned_users.all()) == [camille]
    assert "Ajout : Camille Martin." in content
    assert 'id="licence-state" hx-swap-oob="true"' in content and "1 / 1 postes" in content
    assert (
        'id="licence-events" hx-swap-oob="true"' in content and "ajout de Camille Martin" in content
    )
    assert " autofocus" in content  # on enchaîne les ajouts au clavier

    technician_client.post(url, {"action": "add", "person": julie.pk}, headers=HTMX)
    content = technician_client.post(
        url, {"action": "add", "person": julie.pk}, headers=HTMX
    ).content.decode()
    assert "Dépassement" in content  # 2 personnes pour 1 poste
    assert licence.events.filter(new_value="ajout de Julie Conseil").count() == 1  # pas de doublon

    technician_client.post(url, {"action": "remove", "person": camille.pk}, headers=HTMX)
    assert list(licence.assigned_users.all()) == [julie]
    assert licence.events.filter(kind="affectation", new_value="retrait de Camille Martin").exists()

    # Sans JavaScript : retour sur la fiche avec un message.
    response = technician_client.post(url, {"action": "remove", "person": julie.pk})
    assert response.status_code == 302 and not licence.assigned_users.exists()


def test_personne_inactive_jamais_ajoutee(technician_client):
    licence = LicenceFactory()
    gone = DirectoryUserFactory(is_active=False)
    url = reverse("inventory:licence_people", args=[licence.pk])
    technician_client.post(url, {"action": "add", "person": gone.pk}, headers=HTMX)
    assert not licence.assigned_users.exists()


@pytest.mark.parametrize(
    "data",
    [{"action": "add"}, {"action": "vider", "person": "1"}, {"action": "add", "person": "x"}],
)
def test_demande_invalide(technician_client, data):
    url = reverse("inventory:licence_people", args=[LicenceFactory().pk])
    assert technician_client.post(url, data).status_code == 400


def test_licence_microsoft_en_lecture_seule(technician_client, camille):
    licence = Licence.objects.create(name="M365", seats=5, microsoft_sku_id=camille.entra_id)
    url = reverse("inventory:licence_people", args=[licence.pk])
    assert technician_client.post(url, {"action": "add", "person": camille.pk}).status_code == 400
    page = technician_client.get(reverse("inventory:licence_detail", args=[licence.pk]))
    assert "Ajouter une personne" not in page.content.decode()
    assert "Retirer" not in page.content.decode()


def test_creation_avec_personnes(technician_client, camille, julie):
    """À la création, la liste vit dans des champs cachés et s'enregistre avec la licence."""
    draft = reverse("inventory:licence_people_draft")
    content = technician_client.post(
        draft, {"action": "add", "person": julie.pk, "assigned_users": [camille.pk]}, headers=HTMX
    ).content.decode()
    assert content.count('name="assigned_users"') == 2 and 'form="licence-form"' in content
    assert "Armosa Élevage" in content and "Invités" in content
    content = technician_client.post(
        draft,
        {"action": "remove", "person": camille.pk, "assigned_users": [camille.pk, julie.pk]},
        headers=HTMX,
    ).content.decode()
    assert f'name="assigned_users" value="{julie.pk}"' in content
    assert f'value="{camille.pk}" form' not in content
    assert not Licence.objects.exists()  # rien d'enregistré avant « Créer la licence »

    gone = DirectoryUserFactory(is_active=False)
    response = technician_client.post(
        reverse("inventory:licence_new"),
        {"name": "Claude", "seats": 33, "assigned_users": [julie.pk, gone.pk, "x"]},
    )
    assert response.status_code == 302
    assert list(Licence.objects.get().assigned_users.all()) == [julie]


def test_creation_invalide_garde_la_liste(technician_client, camille):
    response = technician_client.post(
        reverse("inventory:licence_new"), {"name": "", "assigned_users": [camille.pk]}
    )
    assert response.status_code == 200
    assert f'name="assigned_users" value="{camille.pk}"' in response.content.decode()


def test_recherche(technician_client, camille, julie):
    DirectoryUserFactory(display_name="Camille Partie", is_active=False)
    licence = LicenceFactory()
    licence.assigned_users.add(julie)
    search = reverse("inventory:licence_people_search")

    content = technician_client.get(search, {"q": "cam", "licence": licence.pk}).content.decode()
    assert "Camille Martin" in content and "camille@armosa.test · Armosa Élevage" in content
    assert "Camille Partie" not in content  # inactive
    people_url = reverse("inventory:licence_people", args=[licence.pk])
    assert f'hx-post="{people_url}"' in content

    content = technician_client.get(search, {"q": "exemple", "licence": licence.pk}).content
    assert "déjà ajoutée" in content.decode()  # Julie est déjà sur la licence
    content = technician_client.get(
        search, {"q": "cam mart", "assigned_users": [camille.pk]}
    ).content.decode()
    assert "Camille Martin" not in content  # déjà dans la liste de création
    assert technician_client.get(search, {"q": "c"}).content.decode().strip() == ""


def test_reserve_aux_techniciens(no_role_client, camille):
    licence = LicenceFactory()
    url = reverse("inventory:licence_people", args=[licence.pk])
    assert no_role_client.post(url, {"action": "add", "person": camille.pk}).status_code == 403
    search = reverse("inventory:licence_people_search")
    assert no_role_client.get(search, {"q": "cam"}).status_code == 403
