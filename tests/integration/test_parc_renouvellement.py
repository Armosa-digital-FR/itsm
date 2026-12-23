"""Renouvellement du parc PC et téléphones (FR-066 à FR-066d)."""

import datetime as dt
from decimal import Decimal

import httpx
import pytest
import respx
from django.urls import reverse
from django.utils import timezone

from core.graph import GRAPH_ROOT, GraphClient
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
    assert {p.renewal_cycle_years for p in PcProfile.objects.all()} == {3}
    assert {p.renewal_cycle_years for p in PhoneType.objects.all()} == {3}


def test_un_seul_profil_par_defaut():
    PcProfile.objects.create(name="Nouveau", is_default=True)
    assert list(PcProfile.objects.filter(is_default=True).values_list("name", flat=True)) == [
        "Nouveau"
    ]


def test_propriete_saisie_sinon_societe():
    device = EquipmentFactory()
    assert device.effective_ownership == OWN.SOCIETE and not device.is_personal
    device.intune_owner_type = "personal"  # téléphones société inscrits en « personnel »
    assert not device.is_personal
    device.ownership = OWN.PERSONNEL  # seule la saisie ITSM rend un appareil personnel
    assert device.is_personal


def test_mise_en_service_par_defaut_intune_sinon_achat():
    device = EquipmentFactory(purchase_date=dt.date(2022, 5, 1))
    assert device.intune_service_date is None
    assert device.default_service_date == device.renewal_start == dt.date(2022, 5, 1)
    device.intune_enrolled_at = timezone.make_aware(dt.datetime(2024, 2, 22, 10, 0))
    assert device.intune_service_date == dt.date(2024, 2, 22) == device.renewal_start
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
    assert device.intune_owner_type == "personal" and not device.is_personal
    assert device.imei == "353565915450196"


def test_saisie_des_champs_de_renouvellement(technician_client):
    device = EquipmentFactory(source="intune", name="PC-ENGIS-01")
    url = reverse("inventory:equipment_detail", args=[device.pk])
    form = technician_client.get(url).context["form"]
    assert form.fields["ownership"].choices[0] == ("", "Société (par défaut)")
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


# --- Étape 2 : calcul (FR-066b) -------------------------------------------------------

from inventory.models import EquipmentType, PersonEquipmentPlan  # noqa: E402
from inventory.services import renewal  # noqa: E402
from tests.factories import DirectoryUserFactory  # noqa: E402

TODAY = dt.date(2026, 12, 9)


def kind(name):
    return EquipmentType.objects.get_or_create(name=name)[0]


def pc(person=None, year=None, **extra):
    return EquipmentFactory(
        type=kind("PC"),
        assigned_to=person,
        status="en_utilisation" if person else "stock",
        purchase_date=dt.date(year, 6, 1) if year else None,
        **extra,
    )


def phone(person=None, year=None, **extra):
    extra.setdefault("manufacturer", "Apple")
    return EquipmentFactory(
        type=kind("Téléphone"),
        assigned_to=person,
        status="en_utilisation" if person else "stock",
        purchase_date=dt.date(year, 6, 1) if year else None,
        **extra,
    )


def plan(person, profile='Standard 16"', need="oui", **extra):
    return PersonEquipmentPlan.objects.create(
        person=person, pc_profile=PcProfile.objects.get(name=profile), phone_need=need, **extra
    )


@pytest.fixture
def ctx():
    return renewal.Context(today=TODAY)


@pytest.mark.parametrize(
    ("year", "priority", "renewal_year"),
    [
        (2023, renewal.URGENT, 2026),
        (2021, renewal.URGENT, 2024),
        (2024, renewal.NEXT_YEAR, 2027),
        (2025, renewal.OK, 2028),
    ],
)
def test_priorite_d_un_appareil(ctx, year, priority, renewal_year):
    result = renewal.device_renewal(pc(year=year), 3, ctx.year)
    assert (result.priority, result.renewal_year, result.age) == (
        priority,
        renewal_year,
        2026 - year,
    )


def test_sans_date_a_completer(ctx):
    assert renewal.device_renewal(pc(), 3, ctx.year).priority == renewal.TO_COMPLETE


def test_cycle_selon_le_profil_et_le_type_de_telephone(ctx):
    PcProfile.objects.filter(name="MAC").update(renewal_cycle_years=5)
    PhoneType.objects.filter(name="iPhone").update(renewal_cycle_years=4)
    person = DirectoryUserFactory()
    plan(person, profile="MAC", need="oui")
    pc(person, 2023)
    phone(person, 2023)
    result = renewal.person_renewal(person, renewal.Context(today=TODAY))
    assert (result.pc.current.cycle, result.pc.current.renewal_year) == (5, 2028)
    assert result.pc.priority == renewal.OK
    assert (result.phone.current.cycle, result.phone.current.renewal_year) == (4, 2027)
    assert result.phone.priority == renewal.NEXT_YEAR
    # Sans personne : profil par défaut pour un PC, type reconnu au fabricant pour un téléphone.
    ctx = renewal.Context(today=TODAY)
    assert ctx.renewal(pc(None, 2023)).cycle == PcProfile.default().renewal_cycle_years
    assert ctx.renewal(phone(None, 2023)).cycle == 4
    assert ctx.renewal(phone(None, 2023, manufacturer="Nokia")).cycle == renewal.DEFAULT_CYCLE


def test_personne_pc_le_plus_recent_et_a_recuperer(ctx):
    person = DirectoryUserFactory()
    plan(person, need="non")
    old, new = pc(person, 2020), pc(person, 2025)
    result = renewal.person_renewal(person, ctx)
    assert result.pc.current.device == new and result.pc.priority == renewal.OK
    assert [r.device for r in result.pc.to_recover] == [old]
    assert result.pc.cost == Decimal("1100")
    assert result.phone.priority is None and result.priority == renewal.OK


def test_appareil_prevu_absent_a_completer(ctx):
    person = DirectoryUserFactory()
    plan(person, profile="MAC", need="oui", phone_type=PhoneType.objects.get(name="Samsung"))
    result = renewal.person_renewal(person, ctx)
    assert result.pc.priority == renewal.TO_COMPLETE and result.pc.cost == Decimal("4000")
    assert result.phone.priority == renewal.TO_COMPLETE and result.phone.cost == Decimal("800")


def test_pas_de_pc_tout_pc_a_recuperer(ctx):
    person = DirectoryUserFactory()
    plan(person, profile="Pas de PC", need="non")
    device = pc(person, 2024)
    result = renewal.person_renewal(person, ctx)
    assert result.pc.priority is None and result.pc.current is None
    assert [r.device for r in result.pc.to_recover] == [device]
    assert result.priority is None and result.label == "—"


def test_sans_plan_profil_par_defaut_a_verifier(ctx):
    person = DirectoryUserFactory()
    device = phone(person, 2023)
    result = renewal.person_renewal(person, ctx)
    assert result.profile.name == "À vérifier" and result.plan.phone_need == "a_verifier"
    assert result.pc.priority == renewal.TO_COMPLETE
    assert result.phone.current.device == device and result.phone.priority == renewal.URGENT
    assert result.phone.cost == Decimal("900")  # iPhone reconnu au fabricant Apple
    assert result.priority == renewal.URGENT and result.label == "1 - Urgent"


def test_byod_et_retires_hors_calcul(ctx):
    person = DirectoryUserFactory()
    plan(person, need="oui")
    byod = phone(person, 2020, ownership="personnel")
    pc(person, 2019, intune_removed_at=timezone.now())
    result = renewal.person_renewal(person, ctx)
    assert result.phone.current is None and result.personal == [byod]
    assert result.pc.current is None and result.pc.priority == renewal.TO_COMPLETE


def test_personnes_suivies(ctx):
    active, shared = DirectoryUserFactory(), DirectoryUserFactory()
    DirectoryUserFactory(is_active=False)
    PersonEquipmentPlan.objects.create(person=shared, excluded=True)
    DirectoryUserFactory(job_title="", display_name="ADM Hugo Girard")  # compte d'administration
    DirectoryUserFactory(job_title="  ", display_name="svc-sauvegarde")  # compte de service
    DirectoryUserFactory(email="")  # sans e-mail
    assert list(renewal.people()) == [active]


def test_synthese(ctx):
    a, b, c = DirectoryUserFactory(), DirectoryUserFactory(), DirectoryUserFactory()
    plan(a, need="non")
    pc(a, 2022)  # urgent, renouvelé en 2025
    plan(b, profile="MAC", need="oui")
    pc(b, 2024)  # 2027 : année prochaine
    phone(b, 2025)  # 2028
    plan(c, profile="Pas de PC", need="non")
    summary = renewal.summary(renewal.rows(ctx=ctx), ctx)
    urgent, next_year, _, ok = summary["by_priority"]
    assert (urgent["pc"]["count"], urgent["pc"]["cost"]) == (1, Decimal("1100"))
    assert (next_year["pc"]["count"], next_year["pc"]["cost"]) == (1, Decimal("4000"))
    assert ok["phone"]["count"] == 1 and ok["phone"]["cost"] == Decimal("900")
    assert [p["label"] for p in summary["plan"]] == ["≤ 2026 (retard)", "2027", "2028", "2029"]
    assert [p["cost"] for p in summary["plan"]] == [
        Decimal("1100"),
        Decimal("4000"),
        Decimal("900"),
        0,
    ]
    names = [b["name"] for b in summary["budget"]]
    assert names == ['Standard 16"', "MAC"]
    assert summary["people"] == 3


def test_non_rattaches(ctx):
    stock = pc(None, 2022)
    gone = DirectoryUserFactory(is_active=False)
    old_account = pc(gone, 2023)
    room = DirectoryUserFactory()
    PersonEquipmentPlan.objects.create(person=room, excluded=True)
    room_pc = pc(room, 2024)
    service_pc = pc(DirectoryUserFactory(job_title=""), 2024)  # compte de service
    pc(DirectoryUserFactory(), 2024)  # rattaché : absent
    phone(None, 2024, ownership="personnel")  # personnel : absent
    items = {i["device"]: i["reason"] for i in renewal.unattached(ctx)}
    assert items == {
        stock: "stock",
        old_account: "inactive",
        room_pc: "excluded",
        service_pc: "not_employee",
    }


# --- Étape 3 : écrans (FR-066c) -------------------------------------------------------


def test_filtre_priorite_pc(technician_client):
    """La priorité PC ne regarde que le PC : un téléphone urgent ne compte pas."""
    zoe, alain, lou = (DirectoryUserFactory(display_name=n) for n in ("Zoé", "Alain", "Lou"))
    plan(zoe, need="oui")
    pc(zoe, 2025)  # PC OK…
    phone(zoe, 2021)  # … téléphone urgent : priorité globale 1
    plan(alain, need="non")
    pc(alain, 2021)  # PC urgent
    plan(lou, profile="Pas de PC", need="non")
    url = reverse("inventory:renewal_list")

    def people(**params):
        rows = technician_client.get(url, params).context["rows"]
        return {r.person for r in rows} & {zoe, alain, lou}

    assert people(priority="1") == {zoe, alain}
    assert people(pc_priority="1") == {alain}
    assert people(pc_priority="4") == {zoe}
    assert people(pc_priority="aucun") == {lou}
    page = technician_client.get(url).content.decode()
    assert "Priorité PC" in page and "Pas de PC prévu" in page


def test_page_renouvellement_filtres_et_tri(technician_client):
    be = SubsidiaryFactory(name="Armosa SA", country="Belgique")
    fr = SubsidiaryFactory(name="Armosa SAS", country="France")
    zoe = DirectoryUserFactory(display_name="Zoé", subsidiary=be)
    alain = DirectoryUserFactory(display_name="Alain", subsidiary=fr)
    plan(zoe, need="non")
    pc(zoe, 2021)
    plan(alain, need="non")
    pc(alain, 2025)
    url = reverse("inventory:renewal_list")

    def people(**params):
        rows = technician_client.get(url, params).context["rows"]
        return [r.person for r in rows if r.person in (zoe, alain)]  # hors compte du technicien

    assert people() == [zoe, alain]  # urgents d'abord
    assert people(tri="personne") == [alain, zoe]
    assert people(tri="-personne") == [zoe, alain]
    assert people(country="France") == [alain]
    assert people(priority="1") == [zoe]
    assert people(profile=PcProfile.default().pk) == []
    assert people(profile=PcProfile.objects.get(name='Standard 16"').pk) == [zoe, alain]
    content = technician_client.get(url).content.decode()
    assert "1 - Urgent" in content and "4 - OK" in content


def test_export_csv(technician_client):
    person = DirectoryUserFactory(display_name="Léa")
    plan(person, need="non", notes="Écran à prévoir")
    pc(person, 2022, model="Latitude 5540", serial_number="HK3BPX3")
    content = technician_client.get(reverse("inventory:renewal_export")).content.decode()
    header, row = content.splitlines()[:2]
    assert header.startswith("﻿Personne;E-mail;Pays")
    cells = row.split(";")
    assert cells[0] == "Léa" and "HK3BPX3" in cells and "1 - Urgent" in cells
    assert cells[-1] == "Écran à prévoir"


def test_synthese_et_non_rattaches(technician_client):
    pc(None, 2022)
    assert technician_client.get(reverse("inventory:renewal_summary")).status_code == 200
    response = technician_client.get(reverse("inventory:renewal_unattached"))
    assert len(response.context["items"]) == 1
    assert "Sans utilisateur" in response.content.decode()


def test_fiche_personne_et_modification(technician_client):
    person = DirectoryUserFactory()
    pc(person, 2022)
    url = reverse("directory:person", args=[person.entra_id])
    content = technician_client.get(url).content.decode()
    assert 'id="equipement-prevu"' in content and "1 - Urgent" in content
    mac = PcProfile.objects.get(name="MAC")
    response = technician_client.post(
        reverse("inventory:equipment_plan", args=[person.entra_id]),
        {"pc_profile": mac.pk, "phone_need": "non", "notes": "Graphiste"},
    )
    assert response.status_code == 302 and response["Location"].endswith("#equipement-prevu")
    saved = PersonEquipmentPlan.objects.get(person=person)
    assert (saved.pc_profile, saved.phone_need, saved.notes) == (mac, "non", "Graphiste")
    response = technician_client.post(
        reverse("inventory:equipment_plan", args=[person.entra_id]), {"phone_need": "peut-être"}
    )
    assert PersonEquipmentPlan.objects.get(person=person).phone_need == "non"


def test_fiche_equipement_renouvellement(technician_client):
    device = pc(DirectoryUserFactory(), 2022)
    content = technician_client.get(
        reverse("inventory:equipment_detail", args=[device.pk])
    ).content.decode()
    assert "À renouveler en" in content and "2025" in content
    byod = phone(DirectoryUserFactory(), 2022, ownership="personnel")
    content = technician_client.get(
        reverse("inventory:equipment_detail", args=[byod.pk])
    ).content.decode()
    assert "Appareil personnel : hors renouvellement." in content


def test_pages_sans_requete_par_personne(technician_client, django_assert_max_num_queries):
    for i in range(15):
        person = DirectoryUserFactory(subsidiary=SubsidiaryFactory(country="France"))
        plan(person, phone_type=PhoneType.objects.first())
        pc(person, 2020 + i % 6)
        phone(person, 2021 + i % 5)
    for name in ("inventory:renewal_list", "inventory:renewal_summary"):
        with django_assert_max_num_queries(20):
            assert technician_client.get(reverse(name)).status_code == 200


# --- Retours : dates, formulaire, à vendre (FR-066a, FR-066e) ------------------------


def test_date_de_mise_en_service_preremplie(technician_client):
    device = pc(
        DirectoryUserFactory(),
        source="intune",
        intune_enrolled_at=timezone.make_aware(dt.datetime(2024, 3, 12)),
    )
    url = reverse("inventory:equipment_detail", args=[device.pk])
    form = technician_client.get(url).context["form"]
    assert form["renewal_from"].value() == dt.date(2024, 3, 12)
    assert "Par défaut, l'inscription Intune (12/03/2024)" in form.fields["renewal_from"].help_text
    data = {"site": device.site.pk, "status": "en_utilisation", "renewal_from": "2024-03-12"}
    technician_client.post(url, data)
    device.refresh_from_db()
    assert device.renewal_from is None  # date Intune inchangée : rien n'est saisi
    technician_client.post(url, {**data, "renewal_from": "2021-09-01"})
    device.refresh_from_db()
    assert device.renewal_from == dt.date(2021, 9, 1)
    event = EquipmentEvent.objects.filter(equipment=device, data__field="renewal_from").get()
    assert event.new_value == "01/09/2021"
    technician_client.post(url, {**data, "renewal_from": ""})  # vidée : retour à Intune
    device.refresh_from_db()
    assert device.renewal_from is None and device.renewal_start == dt.date(2024, 3, 12)


def test_formulaire_par_sections(technician_client):
    device = pc(DirectoryUserFactory(), 2022)
    form = technician_client.get(reverse("inventory:equipment_detail", args=[device.pk])).context[
        "form"
    ]
    titles = [g["title"] for g in form.groups()]
    assert titles[:3] == ["Identification", "Emplacement et état", "Mise en service et achat"]
    assert "for_sale" not in form.fields  # rattaché : pas de vente possible


def test_a_vendre_reserve_aux_pc_non_rattaches(technician_client, ctx):
    stock = pc(None, 2020)
    assert renewal.can_be_sold(stock)
    assert not renewal.can_be_sold(pc(DirectoryUserFactory(), 2020))
    assert not renewal.can_be_sold(phone(None, 2020))
    url = reverse("inventory:equipment_for_sale", args=[stock.pk])
    response = technician_client.post(url, {"for_sale": "1"})
    assert response["Location"].endswith(f"#equipement-{stock.pk}")
    stock.refresh_from_db()
    assert stock.for_sale
    item = next(i for i in renewal.unattached(ctx) if i["device"] == stock)
    assert (item["label"], item["tone"]) == ("À vendre", "info")
    page = technician_client.get(reverse("inventory:renewal_unattached")).content.decode()
    assert "Retirer de la vente" in page
    summary = renewal.summary(renewal.rows(ctx=ctx), ctx)
    assert summary["for_sale"] == 1
    technician_client.post(url, {"for_sale": "0"})
    stock.refresh_from_db()
    assert not stock.for_sale


def test_a_vendre_refuse_pour_un_pc_rattache(technician_client):
    device = pc(DirectoryUserFactory(), 2020)
    response = technician_client.post(
        reverse("inventory:equipment_for_sale", args=[device.pk]), {"for_sale": "1"}, follow=True
    )
    device.refresh_from_db()
    assert not device.for_sale
    assert "Seul un PC non rattaché peut être mis en vente." in response.content.decode()
    # Même par le formulaire de la fiche : ignoré côté serveur.
    url = reverse("inventory:equipment_detail", args=[device.pk])
    technician_client.post(url, {"site": device.site.pk, "status": "stock", "for_sale": "on"})
    device.refresh_from_db()
    assert not device.for_sale


def test_reaffecte_n_est_plus_a_vendre(technician_client):
    device = pc(None, 2020, for_sale=True)
    person = DirectoryUserFactory()
    technician_client.post(
        reverse("inventory:equipment_assign", args=[device.pk]), {"assigned_to": person.pk}
    )
    device.refresh_from_db()
    assert device.assigned_to == person and not device.for_sale


def test_onglets_suivi_des_utilisateurs_en_premier(technician_client):
    response = technician_client.get(reverse("inventory:renewal_list"))
    tabs = [t["label"] for t in response.context["tabs"]]
    assert tabs == ["Suivi des utilisateurs", "Équipements", "Synthèse", "Non rattachés"]
    nav = {i["label"]: i for i in response.context["nav_items"]}
    assert nav["Parc"]["url"] == reverse("inventory:renewal_list") and nav["Parc"]["active"]
    assert "<h1>Suivi des utilisateurs</h1>" in response.content.decode()


def test_telephone_personnel_dans_intune_suivi_comme_societe(admin_client_itsm):
    person = DirectoryUserFactory(display_name="Léa Martin")
    plan(person, need="oui")
    device = phone(person, 2021)
    device.intune_owner_type = "personal"
    device.save()
    content = admin_client_itsm.get(reverse("inventory:renewal_list")).content.decode()
    assert reverse("inventory:equipment_detail", args=[device.pk]) in content
    assert " · personnel" not in content
    device.ownership = OWN.PERSONNEL
    device.save()
    content = admin_client_itsm.get(reverse("inventory:renewal_list")).content.decode()
    assert " · personnel</div>" in content  # visible, hors renouvellement
