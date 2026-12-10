"""Import du fichier Excel de suivi du parc (FR-066d)."""

import datetime as dt
import io

import openpyxl
import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse
from django.utils import timezone

from core.models import AuditEntry
from inventory.models import EquipmentType, PersonEquipmentPlan, PhoneType
from inventory.services import parc_import
from tests.factories import DirectoryUserFactory, EquipmentFactory, SubsidiaryFactory

pytestmark = pytest.mark.django_db
URL = reverse("inventory:renewal_import")
HEADERS = [
    "Pays", "Entité", "Site", "Nom", "Prénom", "E-mail", "Fonction", "Profil PC", "PC – Modèle",
    "PC – N° de série", "PC – Année mise en route", "Besoin téléphone", "Tél. – Modèle",
    "Tél. – IMEI / N° série", "Tél. – Année mise en route", "Type", "Remarques",
    "Compte Entra / AD",
]  # fmt: skip


def workbook(rows, shared=(), email=True) -> SimpleUploadedFile:
    book = openpyxl.Workbook()
    sheet = book.active
    sheet.title = "Parc par utilisateur"
    headers = HEADERS if email else [h for h in HEADERS if h != "E-mail"]
    sheet.append(headers)
    for row in rows:
        sheet.append([row.get(h) for h in headers])
    other = book.create_sheet("Appareils non rattachés")
    other.append(["Statut", "Utilisateur", "UPN", "Source"])
    for upn in shared:
        other.append(["Compte partagé / de service", "Salle", upn, "Entra"])
    other.append(["Sans utilisateur (stock ?)", "(aucun)", "", "Intune"])
    buffer = io.BytesIO()
    book.save(buffer)
    return SimpleUploadedFile(
        "parc.xlsx",
        buffer.getvalue(),
        content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )


def kind(name):
    return EquipmentType.objects.get_or_create(name=name)[0]


@pytest.fixture
def setup():
    be = SubsidiaryFactory(name="Armosa SA", country="")
    lea = DirectoryUserFactory(
        display_name="Léa Martin", given_name="Léa", surname="Martin", email="lea@armosa.test"
    )
    rony = DirectoryUserFactory(
        display_name="Rony Abou", given_name="Rony", surname="Abou", email="rony@armosa.test"
    )
    room = DirectoryUserFactory(upn="salle.engis@armosa.test", email="salle.engis@armosa.test")
    pc = EquipmentFactory(
        type=kind("PC"),
        assigned_to=lea,
        serial_number="HX5RPL3",
        intune_enrolled_at=timezone.make_aware(dt.datetime(2024, 3, 1)),
    )
    phone = EquipmentFactory(type=kind("Téléphone"), assigned_to=rony, imei="351175551392454")
    rows = [
        {
            "Pays": "Belgique", "Entité": "Armosa SA", "Nom": "MARTIN", "Prénom": "Léa",
            "E-mail": "Lea@Armosa.test", "Profil PC": 'Commercial 14" tactile',
            "PC – N° de série": "hx5rpl3", "PC – Année mise en route": 2022,
            "Besoin téléphone": "Oui", "Type": "IPHONE", "Remarques": "Ré-enrôlé en 2024",
            "Compte Entra / AD": "Actif",
        },
        {
            "Pays": "Belgique", "Entité": "Armosa SA", "Nom": "Abou", "Prénom": "Rony",
            "Profil PC": "Standard 16\"", "Besoin téléphone": "À vérifier",
            "Tél. – IMEI / N° série": 351175551392454, "Tél. – Année mise en route": 2021,
            "PC – N° de série": "INCONNU1", "PC – Modèle": "Latitude 5530",
            "Compte Entra / AD": "Actif",
        },
        {"Nom": "BARRY", "Prénom": "Kadiatou", "Profil PC": "Pas de PC",
         "Compte Entra / AD": "Introuvable"},
        {"Nom": "Inconnu", "Prénom": "Jean", "E-mail": "jean@ailleurs.test",
         "Entité": "Filiale fantôme", "Pays": "Espagne",
         "Profil PC": "Ultra", "Compte Entra / AD": "Actif"},
    ]  # fmt: skip
    return {
        "be": be,
        "lea": lea,
        "rony": rony,
        "room": room,
        "pc": pc,
        "phone": phone,
        "rows": rows,
    }


def test_apercu_sans_ecriture(admin_client_itsm, setup):
    response = admin_client_itsm.post(
        URL, {"action": "analyser", "fichier": workbook(setup["rows"], ["salle.engis@armosa.test"])}
    )
    assert response.status_code == 200
    report = response.context["report"]
    counts, issues = report["counts"], report["issues"]
    assert counts["plans"] == 2 and counts["by_email"] == 1 and counts["by_nom"] == 1
    assert counts["devices_found"] == 2 and counts["dated"] == 2 and counts["excluded"] == 1
    assert [i["name"] for i in issues["no_account"]] == ["Kadiatou BARRY"]
    assert [i["detail"] for i in issues["unmatched"]] == ["jean@ailleurs.test"]
    assert [i["detail"] for i in issues["devices"]] == ["PC Latitude 5530 · INCONNU1"]
    assert issues["entities"] == ["Filiale fantôme"]
    assert [i["name"] for i in issues["by_name"]] == ["Rony Abou"]
    assert not PersonEquipmentPlan.objects.exists()  # rien d'écrit à l'aperçu
    content = response.content.decode()
    assert "Personnes introuvables dans l'annuaire (1)" in content
    assert "Appareils introuvables dans l'ITSM (1)" in content


def test_import_confirme(admin_client_itsm, setup):
    admin_client_itsm.post(
        URL, {"action": "analyser", "fichier": workbook(setup["rows"], ["salle.engis@armosa.test"])}
    )
    response = admin_client_itsm.post(URL, {"action": "importer"})
    assert response.status_code == 302 and response["Location"] == reverse("inventory:renewal_list")
    lea = PersonEquipmentPlan.objects.get(person=setup["lea"])
    assert lea.pc_profile.name == 'Commercial 14" tactile' and lea.phone_need == "oui"
    assert lea.phone_type == PhoneType.objects.get(name="iPhone")
    assert lea.notes == "Ré-enrôlé en 2024"
    rony = PersonEquipmentPlan.objects.get(person=setup["rony"])
    assert rony.pc_profile.name == 'Standard 16"' and rony.phone_need == "a_verifier"
    setup["pc"].refresh_from_db()
    setup["phone"].refresh_from_db()
    assert setup["pc"].renewal_from == dt.date(2022, 1, 1)  # diffère de l'inscription 2024
    assert setup["phone"].renewal_from == dt.date(2021, 1, 1)
    assert PersonEquipmentPlan.objects.get(person=setup["room"]).excluded
    setup["be"].refresh_from_db()
    assert setup["be"].country == "Belgique"
    assert AuditEntry.objects.filter(action="parc.import").exists()
    # Relancé : mise à jour sans doublon, dates déjà justes non retouchées.
    admin_client_itsm.post(URL, {"action": "analyser", "fichier": workbook(setup["rows"])})
    report = admin_client_itsm.get(URL)  # nouvel affichage : formulaire
    assert report.status_code == 200
    admin_client_itsm.post(URL, {"action": "analyser", "fichier": workbook(setup["rows"])})
    assert admin_client_itsm.session[parc_import_key()]["counts"]["dated"] == 0
    admin_client_itsm.post(URL, {"action": "importer"})
    assert PersonEquipmentPlan.objects.filter(person=setup["lea"]).count() == 1


def parc_import_key():
    from inventory.views import IMPORT_SESSION_KEY

    return IMPORT_SESSION_KEY


def test_meme_annee_que_l_inscription_rien_a_corriger(setup):
    rows = [dict(setup["rows"][0], **{"PC – Année mise en route": 2024})]
    report = parc_import.analyze(parc_import.read_workbook(workbook(rows)))
    assert report["counts"].get("dated", 0) == 0


def test_sans_colonne_e_mail_par_le_nom(admin_client_itsm, setup):
    response = admin_client_itsm.post(
        URL, {"action": "analyser", "fichier": workbook(setup["rows"], email=False)}
    )
    report = response.context["report"]
    assert not report["has_email"] and report["counts"]["by_nom"] == 2
    assert "Pas de colonne e-mail" in response.content.decode()


def test_homonymes_non_rapproches(setup):
    DirectoryUserFactory(display_name="Léa Martin", given_name="Léa", surname="Martin")
    rows = [dict(setup["rows"][0], **{"E-mail": ""})]
    report = parc_import.analyze(parc_import.read_workbook(workbook(rows)))
    assert report["issues"]["unmatched"][0]["detail"] == "homonymes dans l'annuaire"


def test_valeurs_inconnues_signalees(setup):
    rows = [dict(setup["rows"][0], **{"Profil PC": "Ultra", "Type": "NOKIA"})]
    report = parc_import.analyze(parc_import.read_workbook(workbook(rows)))
    details = [i["detail"] for i in report["issues"]["unknown_values"]]
    assert details == ["profil « Ultra »", "téléphone « NOKIA »"]
    assert report["actions"]["plans"][0]["pc_profile"] is None


def test_fichier_invalide(admin_client_itsm):
    bad = SimpleUploadedFile("parc.xlsx", b"pas un classeur")
    response = admin_client_itsm.post(URL, {"action": "analyser", "fichier": bad})
    assert response.status_code == 422 and "Fichier illisible" in response.content.decode()
    book = openpyxl.Workbook()
    book.active.title = "Autre"
    buffer = io.BytesIO()
    book.save(buffer)
    response = admin_client_itsm.post(
        URL, {"action": "analyser", "fichier": SimpleUploadedFile("a.xlsx", buffer.getvalue())}
    )
    assert "Onglet « Parc par utilisateur » introuvable" in response.content.decode()
    assert admin_client_itsm.post(URL, {"action": "analyser"}).status_code == 422


def test_apercu_expire_et_annulation(admin_client_itsm, setup):
    response = admin_client_itsm.post(URL, {"action": "importer"}, follow=True)
    assert "Aperçu expiré" in response.content.decode()
    admin_client_itsm.post(URL, {"action": "analyser", "fichier": workbook(setup["rows"])})
    admin_client_itsm.post(URL, {"action": "annuler"})
    assert parc_import_key() not in admin_client_itsm.session


def test_lien_visible_pour_un_administrateur(admin_client_itsm):
    page = reverse("inventory:renewal_list")
    assert "Importer le fichier Excel" in admin_client_itsm.get(page).content.decode()


def test_lien_masque_pour_un_technicien(technician_client):
    page = reverse("inventory:renewal_list")
    assert "Importer le fichier Excel" not in technician_client.get(page).content.decode()


def test_apercu_sans_valeur_inconnue_n_affiche_pas_la_rubrique(admin_client_itsm, setup):
    rows = [setup["rows"][0]]
    content = admin_client_itsm.post(
        URL, {"action": "analyser", "fichier": workbook(rows)}
    ).content.decode()
    assert "Valeurs non reconnues" not in content
