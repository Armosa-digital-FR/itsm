"""Arrivées et départs d'employés : rôle RH, formulaires, checklist (FR-090 à FR-097)."""

from datetime import date, datetime, timedelta

import pytest
import time_machine
from django.core.exceptions import ValidationError
from django.test import Client
from django.urls import reverse
from django.utils import timezone

from core.auth import roles_from_claims
from core.business_time import PARIS
from directory.models import Account
from helpdesk.services import notifications
from onboarding import services
from onboarding.models import Movement, StepTemplate, add_months
from tests.factories import (
    AccountFactory,
    ArrivalFactory,
    DepartureFactory,
    DirectoryUserFactory,
    EquipmentFactory,
    LicenceFactory,
    SiteFactory,
    SubsidiaryFactory,
)

pytestmark = pytest.mark.django_db
LIST = reverse("onboarding:list")


@pytest.fixture
def hr():
    return AccountFactory(hr=True, directory_user__display_name="Maël Garcia")


@pytest.fixture
def hr_client(hr):
    client = Client()
    client.force_login(hr)
    return client


def labels(movement):
    return list(movement.steps.values_list("label", flat=True))


def arrival_data(**extra):
    subsidiary = SubsidiaryFactory(name="Armosa Élevage")
    data = {
        "given_name": "Léon",
        "surname": "Marchand",
        "job_title": "Comptable",
        "department": "Comptabilité",
        "subsidiary": subsidiary.pk,
        "site": SiteFactory(name="Rennes", subsidiary=subsidiary).pk,
        "manager": DirectoryUserFactory(display_name="Dominique Bernard").pk,
        "needs_laptop": "oui",
        "needs_screen": "non",
        "phone": "android",
        "effective_date": (date.today() + timedelta(days=15)).isoformat(),
    }
    data.update(extra)
    return data


# --- Rôle RH -----------------------------------------------------------------------


def test_role_rh_depuis_entra():
    assert roles_from_claims({"roles": ["ITSM.RH"]}) == [Account.ROLE_HR]


def test_rh_n_a_que_l_onglet_arrivees_departs(hr_client, hr):
    assert hr.is_hr and not hr.is_technician and hr.can_use_onboarding
    home = hr_client.get(reverse("core:home"))
    assert home.status_code == 302 and home["Location"] == LIST
    page = hr_client.get(LIST).content.decode()
    assert "Arrivées/départs" in page
    assert reverse("helpdesk:ticket_list") not in page  # pas de menu tickets
    assert "data-notifs" not in page  # pas de centre de notifications
    assert hr_client.get(reverse("helpdesk:ticket_list")).status_code == 403
    assert hr_client.get(reverse("inventory:equipment_list")).status_code == 403
    assert hr_client.get(reverse("directory:search"), {"q": "Dom"}).status_code == 200


def test_le_menu_des_techniciens_a_l_onglet(technician_client):
    page = technician_client.get(reverse("core:home")).content.decode()
    assert f'href="{LIST}"' in page and "Arrivées et départs" in page  # section d'accueil


# --- Arrivée -----------------------------------------------------------------------


def test_champs_obligatoires_de_l_arrivee(hr_client):
    response = hr_client.post(reverse("onboarding:arrival_new"), {})
    assert response.status_code == 422
    errors = response.context["form"].errors
    assert set(errors) == {
        "given_name",
        "surname",
        "job_title",
        "department",
        "subsidiary",
        "manager",
        "site",
        "needs_laptop",
        "needs_screen",
        "phone",
        "effective_date",
    }
    assert errors["needs_laptop"] == ["Répondez par oui ou par non."]
    assert errors["phone"] == ["Choisissez Non, Apple ou Android."]
    assert errors["manager"] == ["Choisissez le N+1 dans l'annuaire."]
    assert not Movement.objects.exists()


def test_formulaire_licences_cochees_d_office(hr_client):
    page = hr_client.get(reverse("onboarding:arrival_new")).content.decode()
    for name in ("Microsoft (suite Office)", "Claude", "Silae", "Adobe Creative Cloud"):
        assert name in page
    form = hr_client.get(reverse("onboarding:arrival_new")).context["form"]
    assert form["software"].value() == ["microsoft", "claude"]
    movement = ArrivalFactory(software=["silae"])
    edit = hr_client.get(reverse("onboarding:edit", args=[movement.pk])).context["form"]
    assert edit["software"].value() == ["silae"]  # modification : rien d'ajouté d'office


def test_declarer_une_arrivee_cree_la_checklist(hr_client, hr):
    data = arrival_data(
        software=["microsoft", "sage_x3"],
        shared_mailboxes="compta@armosa.eu, paie@armosa.eu",
        chorus_id="CH-42",
        comments="Bureau 12",
    )
    response = hr_client.post(reverse("onboarding:arrival_new"), data)
    movement = Movement.objects.get()
    assert response["Location"] == reverse("onboarding:detail", args=[movement.pk])
    assert movement.kind == Movement.Kind.ARRIVEE and movement.created_by == hr
    assert (movement.needs_laptop, movement.needs_screen, movement.needs_phone) == (
        True,
        False,
        True,
    )
    assert movement.phone_os == "android" and movement.phone_label == "Android"
    assert movement.due_date == movement.effective_date
    assert movement.software == ["microsoft", "sage_x3"]
    assert labels(movement) == [
        "Créer le compte dans l'Active Directory en renseignant la fonction (Comptable), "
        "le N+1 (Dominique Bernard) et le site de rattachement (Rennes)",
        "Créer le compte dans Microsoft 365",
        "Attribuer la licence Sage X3",  # pas d'étape pour la suite Microsoft : avec le compte
        "Commander et préparer le PC portable",
        "Commander et préparer le téléphone portable Android",
        "Créer l'accès Chorus",
        "Ajouter aux groupes et listes de diffusion",
        "Donner l'accès aux boîtes mails génériques : compta@armosa.eu, paie@armosa.eu",
        "Remettre le matériel et les accès",
    ]
    page = hr_client.get(response["Location"]).content.decode()
    assert "Arrivée de Léon Marchand" in page and "0 étape faite sur 9" in page
    assert "Bureau 12" in page and "CH-42" in page
    assert "Microsoft (suite Office), Sage X3" in page and "paie@armosa.eu" in page
    assert "step_toggle" not in page and 'role="checkbox"' not in page  # RH : lecture seule


def test_modifier_l_arrivee_resynchronise_la_checklist(technician_client, technician):
    movement = ArrivalFactory(needs_laptop=True, needs_screen=False)
    services.sync_steps(movement)
    laptop = movement.steps.get(label="Commander et préparer le PC portable")
    first = movement.steps.get(label__startswith="Créer le compte dans l'Active Directory")
    services.toggle_step(first, technician, done=True)
    data = arrival_data(needs_laptop="non", needs_screen="oui")
    response = technician_client.post(reverse("onboarding:edit", args=[movement.pk]), data)
    assert response.status_code == 302
    current = labels(movement)
    assert "Commander l'écran supplémentaire" in current  # ajoutée
    assert laptop.label not in current  # plus demandé, pas faite : retirée
    assert first.label in current  # faite : gardée


# --- Départ ------------------------------------------------------------------------


def test_depart_reprend_le_parc(hr_client):
    camille = DirectoryUserFactory(display_name="Camille Martin")
    pc = EquipmentFactory(name="PC-042", serial_number="ABC123", assigned_to=camille)
    LicenceFactory(name="Adobe Acrobat").assigned_users.add(camille)
    end = date.today() + timedelta(days=5)
    response = hr_client.post(
        reverse("onboarding:departure_new"),
        {"employee": camille.pk, "effective_date": end.isoformat()},
    )
    movement = Movement.objects.get()
    assert response.status_code == 302 and movement.due_date == end + timedelta(days=1)
    assert labels(movement) == [
        "Bloquer la connexion du compte",
        "Créer une boîte partagée à partir de la boîte mail",
        "Donner la délégation de la boîte partagée au N+1",
        "Ajouter une réponse automatique sur la boîte partagée",
        "Retirer la licence Adobe Acrobat",
        f"Récupérer {pc.type.name} PC-042 (n° ABC123)",
        "Supprimer les accès X3 et Chorus",
        "Désactiver le compte",
        "Supprimer la boîte partagée (M+3)",
    ]
    deletion = movement.steps.get(label="Supprimer la boîte partagée (M+3)")
    assert deletion.available_on == add_months(end, 3)
    again = hr_client.post(
        reverse("onboarding:departure_new"),
        {"employee": camille.pk, "effective_date": end.isoformat()},
    )
    assert again.status_code == 422
    assert f"Un départ est déjà en cours pour Camille Martin ({movement.reference})" in (
        again.content.decode().replace("&#x27;", "'")
    )


def test_depart_bloque_avant_la_fin_du_contrat(technician_client, technician):
    movement = DepartureFactory(effective_date=date.today() + timedelta(days=3))
    services.sync_steps(movement)
    step = movement.steps.first()
    url = reverse("onboarding:step_toggle", args=[movement.pk, step.pk])
    response = technician_client.post(url, {"fait": "1"}, HTTP_HX_REQUEST="true")
    assert response.status_code == 422
    assert "à partir de la fin du contrat" in response.content.decode()
    step.refresh_from_db()
    assert step.done_at is None
    assert movement.state[0] == f"À partir du {movement.effective_date:%d/%m}"
    page = technician_client.get(reverse("onboarding:detail", args=[movement.pk]))
    assert 'aria-disabled="true" disabled' in page.content.decode()

    with time_machine.travel(timezone.now() + timedelta(days=3)):  # le jour de la fin
        services.toggle_step(step, technician, done=True)
    step.refresh_from_db()
    assert step.done_by == technician


# --- Checklist ---------------------------------------------------------------------


def test_cocher_toutes_les_etapes_termine_le_dossier(technician_client, technician):
    movement = ArrivalFactory()
    services.sync_steps(movement)
    for step in movement.steps.all():
        url = reverse("onboarding:step_toggle", args=[movement.pk, step.pk])
        technician_client.post(url, {"fait": "1"})
    movement.refresh_from_db()
    assert movement.completed_at and movement.assignee == technician  # cocher = prendre
    assert movement.state == ("Terminé", "tag-success")
    last = movement.steps.last()
    url = reverse("onboarding:step_toggle", args=[movement.pk, last.pk])
    technician_client.post(url, {"fait": "0"})
    movement.refresh_from_db()
    assert movement.completed_at is None


def test_etape_ajoutee_a_la_main(technician_client):
    movement = ArrivalFactory()
    services.sync_steps(movement)
    url = reverse("onboarding:step_add", args=[movement.pk])
    response = technician_client.post(url, {"label": "Badge d'accès"}, HTTP_HX_REQUEST="true")
    assert "Badge d&#x27;accès" in response.content.decode()
    custom = movement.steps.get(label="Badge d'accès")
    assert custom.is_custom and movement.steps.last() == custom
    assert technician_client.post(url, {"label": " "}, HTTP_HX_REQUEST="true").status_code == 422

    template_step = movement.steps.first()
    delete = reverse("onboarding:step_delete", args=[movement.pk, template_step.pk])
    assert technician_client.post(delete, HTTP_HX_REQUEST="true").status_code == 422
    delete = reverse("onboarding:step_delete", args=[movement.pk, custom.pk])
    technician_client.post(delete)
    assert not movement.steps.filter(pk=custom.pk).exists()


def test_le_modele_est_modifiable(technician_client):
    movement = ArrivalFactory()
    services.sync_steps(movement)
    StepTemplate.objects.create(kind="arrivee", label="Configurer l'imprimante", order=95)
    ad = movement.steps.get(label__startswith="Créer le compte dans l'Active Directory")
    StepTemplate.objects.filter(pk=ad.template_id).update(is_active=False)
    technician_client.get(reverse("onboarding:detail", args=[movement.pk]))
    current = labels(movement)
    assert "Configurer l'imprimante" in current
    assert ad.label in current  # à l'ouverture, on ne retire rien
    assert labels(ArrivalFactory()) == []  # rien avant la synchronisation
    fresh = ArrivalFactory()
    services.sync_steps(fresh)
    assert not fresh.steps.filter(template_id=ad.template_id).exists()


def test_etape_ad_reprend_fonction_n1_et_site(hr_client):
    """L'étape AD rappelle la fonction, le N+1 et le site à renseigner, et suit le dossier."""
    data = arrival_data()
    hr_client.post(reverse("onboarding:arrival_new"), data)
    movement = Movement.objects.get()
    step = movement.steps.get(label__startswith="Créer le compte dans l'Active Directory")
    assert "fonction (Comptable)" in step.label and "N+1 (Dominique Bernard)" in step.label
    hr_client.post(
        reverse("onboarding:edit", args=[movement.pk]), {**data, "job_title": "Contrôleur"}
    )
    step.refresh_from_db()
    assert "fonction (Contrôleur)" in step.label  # pas faite : l'intitulé suit


def test_telephone_non_apple_ou_android(hr_client):
    hr_client.post(reverse("onboarding:arrival_new"), arrival_data(phone="apple"))
    movement = Movement.objects.get()
    assert "Commander et préparer le téléphone portable Apple" in labels(movement)
    edit = reverse("onboarding:edit", args=[movement.pk])
    assert hr_client.get(edit).context["form"]["phone"].value() == "apple"
    hr_client.post(edit, arrival_data(phone="non"))
    movement.refresh_from_db()
    assert (movement.needs_phone, movement.phone_os, movement.phone_label) == (False, "", "Non")
    assert not any("téléphone" in label for label in labels(movement))  # pas faite : retirée
    old = ArrivalFactory(needs_phone=True)  # déclaré avant le choix Apple / Android
    assert old.phone_label == "Oui"
    assert hr_client.get(reverse("onboarding:edit", args=[old.pk])).context["form"][
        "phone"
    ].value() in (None, "")  # à préciser à la prochaine modification


def test_rh_ne_coche_pas(hr_client):
    movement = ArrivalFactory()
    services.sync_steps(movement)
    step = movement.steps.first()
    url = reverse("onboarding:step_toggle", args=[movement.pk, step.pk])
    assert hr_client.post(url, {"fait": "1"}).status_code == 403


def test_affecter_et_annuler(technician_client, technician, hr_client):
    movement = ArrivalFactory()
    url = reverse("onboarding:assign", args=[movement.pk])
    technician_client.post(url, {"technicien": "moi"})
    movement.refresh_from_db()
    assert movement.assignee == technician
    technician_client.post(url, {"technicien": ""})
    movement.refresh_from_db()
    assert movement.assignee is None

    hr_client.post(reverse("onboarding:cancel", args=[movement.pk]))
    movement.refresh_from_db()
    assert movement.cancelled_at and movement.state[0] == "Annulé"
    edit = hr_client.get(reverse("onboarding:edit", args=[movement.pk]))
    assert edit.status_code == 302  # plus modifiable
    page = hr_client.get(LIST, {"onglet": "annules"}).content.decode()
    assert movement.reference in page


def test_liste_onglets_et_filtre(hr_client):
    arrival = ArrivalFactory(given_name="Léa", surname="Arrive")
    departure = DepartureFactory(employee__display_name="Paul Part")
    done = ArrivalFactory(completed_at=timezone.now())
    page = hr_client.get(LIST).content.decode()
    assert "Léa Arrive" in page and "Paul Part" in page and done.reference not in page
    page = hr_client.get(LIST, {"type": "depart"}).content.decode()
    assert "Paul Part" in page and arrival.reference not in page
    assert done.reference in hr_client.get(LIST, {"onglet": "termines"}).content.decode()
    assert departure.reference.startswith("D-") and arrival.reference.startswith("A-")


# --- Techniciens : accueil et notifications ------------------------------------------


def test_accueil_et_centre_de_notifications(technician_client, technician, hr):
    movement = ArrivalFactory(created_by=hr, given_name="Léon", surname="Marchand")
    ArrivalFactory(created_by=technician)  # déclaré par lui-même : pas une notification
    ArrivalFactory(effective_date=date.today() + timedelta(days=60), created_by=hr)
    home = technician_client.get(reverse("core:home")).content.decode()
    assert "Léon Marchand" in home
    assert notifications.unread_count(technician) == 2
    panel = technician_client.get(reverse("helpdesk:notifications")).content.decode()
    assert "Arrivée de Léon Marchand" in panel and "Déclaré par Maël Garcia" in panel
    last = Movement.objects.filter(created_by=hr).order_by("-pk").first().pk
    assert f'data-notif-last-movement="{last}"' in panel
    technician_client.post(
        reverse("helpdesk:notifications_seen"), {"jusqu_a": 0, "dossiers_jusqu_a": last}
    )
    technician.refresh_from_db()
    assert notifications.unread_count(technician) == 0
    assert movement.pk <= technician.onboarding_seen_pk


# --- Étapes différées (M+3) --------------------------------------------------------


def test_etape_differee_le_dossier_attend(technician):
    end = date(2027, 1, 29)
    movement = DepartureFactory(effective_date=end)
    services.sync_steps(movement)
    deletion = movement.steps.get(label="Supprimer la boîte partagée (M+3)")
    assert deletion.available_on == date(2027, 4, 29)
    assert add_months(date(2027, 1, 31), 1) == date(2027, 2, 28)

    with time_machine.travel(datetime(2027, 1, 29, 10, tzinfo=PARIS), tick=False):
        with pytest.raises(ValidationError, match="à partir du 29/04/2027"):
            services.toggle_step(deletion, technician, done=True)
        for step in movement.steps.exclude(pk=deletion.pk):
            services.toggle_step(step, technician, done=True)
        movement.refresh_from_db()
        assert movement.completed_at is None and movement.waiting_until == date(2027, 4, 29)
        assert movement.state == ("En attente jusqu'au 29/04/2027", "tag-info")
        assert movement.due_date == date(2027, 4, 29) and not movement.is_late()

    with time_machine.travel(datetime(2027, 4, 29, 10, tzinfo=PARIS), tick=False):
        services.toggle_step(deletion, technician, done=True)
    movement.refresh_from_db()
    assert movement.completed_at and movement.waiting_until is None


def test_etape_differee_suit_la_date(hr_client):
    movement = DepartureFactory(effective_date=date(2027, 1, 29))
    services.sync_steps(movement)
    hr_client.post(
        reverse("onboarding:edit", args=[movement.pk]),
        {"employee": movement.employee.pk, "effective_date": "2027-02-15"},
    )
    step = movement.steps.get(label="Supprimer la boîte partagée (M+3)")
    assert step.available_on == date(2027, 5, 15)


def test_migration_reprend_les_licences():
    """Les licences du parc choisies avant la liste fixe deviennent des logiciels."""
    import importlib

    migration = importlib.import_module(
        "onboarding.migrations.0004_logiciels_boites_etapes_differees"
    )
    names = {
        "Claude Team": "claude",
        "Power BI Pro": "powerbi",
        "Sage X3": "sage_x3",
        "Microsoft 365 Business Premium": "microsoft",
        "Adobe Acrobat Pro": "acrobat",
    }
    for name, key in names.items():
        assert next(k for word, k in migration.KEYWORDS if word in name.lower()) == key
