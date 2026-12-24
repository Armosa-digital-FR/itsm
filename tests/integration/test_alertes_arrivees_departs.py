"""Alertes aux techniciens pour les arrivées et départs (FR-098)."""

from datetime import date, datetime, timedelta

import pytest
import time_machine
from django.test import Client
from django.urls import reverse

from core.business_time import PARIS
from helpdesk.models import EmailMessage
from onboarding import alerts, services
from onboarding.models import Movement, MovementAlert
from onboarding.tasks import due_alerts
from tests.factories import (
    AccountFactory,
    ArrivalFactory,
    DepartureFactory,
    DirectoryUserFactory,
    SiteFactory,
)

pytestmark = pytest.mark.django_db
K = MovementAlert.Kind
ALERTS = reverse("helpdesk:ticket_alerts")


def mails():
    return EmailMessage.objects.filter(kind=EmailMessage.Kind.ALERTE_TECHNICIEN).order_by("pk")


@pytest.fixture
def team():
    hugo = AccountFactory(directory_user__display_name="Hugo Girard")
    zoe = AccountFactory(directory_user__display_name="Zoé Bonnet")
    AccountFactory(hr=True)  # les RH ne reçoivent rien
    AccountFactory(is_active=False)
    return hugo, zoe


@pytest.fixture
def hr_client():
    client = Client()
    client.force_login(AccountFactory(hr=True, directory_user__display_name="Maël Garcia"))
    return client


def arrival_post(hr_client, day: date):
    site = SiteFactory(name="Rennes", subsidiary__name="Armosa Élevage")
    return hr_client.post(
        reverse("onboarding:arrival_new"),
        {
            "given_name": "Léon",
            "surname": "Marchand",
            "job_title": "Comptable",
            "department": "Comptabilité",
            "subsidiary": site.subsidiary.pk,
            "site": site.pk,
            "manager": DirectoryUserFactory().pk,
            "needs_laptop": "oui",
            "needs_screen": "non",
            "phone": "apple",
            "effective_date": day.isoformat(),
        },
    )


def test_declaration_previent_tous_les_techniciens(team, hr_client):
    hugo, zoe = team
    arrival_post(hr_client, date.today() + timedelta(days=30))
    movement = Movement.objects.get()
    mail = mails().get()
    assert sorted(mail.to_addresses) == sorted([hugo.email, zoe.email])
    assert mail.subject == (
        f"[ITSM] Arrivée à préparer : Léon Marchand le {movement.effective_date:%d/%m/%Y}"
    )
    assert "Déclaré par Maël Garcia." in mail.body_text
    assert "Matériel : PC portable, téléphone Apple." in mail.body_text
    assert f"/arrivees-departs/{movement.pk}/" in mail.body_text
    assert f"Ouvrir le dossier {movement.reference}" in mail.body_html
    assert list(movement.alerts.values_list("kind", flat=True)) == [K.DECLARATION]


def test_le_technicien_qui_declare_n_est_pas_prevenu(team):
    hugo, zoe = team
    client = Client()
    client.force_login(hugo)
    departing = DirectoryUserFactory(display_name="Paul Part")
    client.post(
        reverse("onboarding:departure_new"),
        {"employee": departing.pk, "effective_date": (date.today() + timedelta(days=9))},
    )
    mail = mails().get()
    assert mail.to_addresses == [zoe.email]
    assert mail.subject.startswith("[ITSM] Départ déclaré : Paul Part, fin du contrat le ")


def test_depart_declare_apres_la_fin_un_seul_mail(team, hr_client):
    departing = DirectoryUserFactory()
    hr_client.post(
        reverse("onboarding:departure_new"),
        {"employee": departing.pk, "effective_date": date.today() - timedelta(days=1)},
    )
    movement = Movement.objects.get()
    assert mails().count() == 1
    assert movement.alerts.get(kind=K.FIN_CONTRAT).sent is False  # notée, pas renvoyée
    assert alerts.send_due_alerts() == 0


def test_jour_de_fin_du_contrat(team):
    hugo, zoe = team
    movement = DepartureFactory(effective_date=date(2027, 1, 8), assignee=zoe)
    services.sync_steps(movement)
    assert alerts.send_due_alerts(date(2027, 1, 7)) == 0
    assert alerts.send_due_alerts(date(2027, 1, 8)) == 1
    mail = mails().get()
    assert mail.to_addresses == [zoe.email]  # le technicien du dossier seulement
    assert "Départ à traiter" in mail.subject and "0 étape faite sur" in mail.body_text
    assert alerts.send_due_alerts(date(2027, 1, 11)) == 0  # une seule fois


def test_rappel_avant_une_arrivee(team):
    # Jeudi 7 janvier 2027 : 3 jours ouvrés avant = lundi 4 (le 1er janvier est férié).
    movement = ArrivalFactory(effective_date=date(2027, 1, 7))
    assert alerts.reminder_date(movement, 3) == date(2027, 1, 4)
    done = ArrivalFactory(
        effective_date=date(2027, 1, 7), completed_at=datetime(2027, 1, 2, tzinfo=PARIS)
    )
    cancelled = ArrivalFactory(
        effective_date=date(2027, 1, 7), cancelled_at=datetime(2027, 1, 2, tzinfo=PARIS)
    )
    assert alerts.send_due_alerts(date(2027, 1, 1)) == 0
    assert alerts.send_due_alerts(date(2027, 1, 4)) == 1
    mail = mails().get()
    assert len(mail.to_addresses) == 2  # non affecté : tous les techniciens
    assert mail.subject == f"[ITSM] Arrivée proche : {movement.person_name} le 07/01/2027"
    assert not done.alerts.exists() and not cancelled.alerts.exists()


def test_nouvelle_date_nouveau_rappel(team, hr_client):
    movement = DepartureFactory(effective_date=date.today() - timedelta(days=2))
    alerts.send_due_alerts()
    assert movement.alerts.filter(kind=K.FIN_CONTRAT).exists()
    later = date.today() + timedelta(days=20)
    hr_client.post(
        reverse("onboarding:edit", args=[movement.pk]),
        {"employee": movement.employee.pk, "effective_date": later.isoformat()},
    )
    assert not movement.alerts.filter(kind=K.FIN_CONTRAT).exists()


def test_tache_seulement_en_heures_ouvrees(team):
    DepartureFactory(effective_date=date(2027, 1, 8))
    with time_machine.travel(datetime(2027, 1, 9, 10, 0, tzinfo=PARIS), tick=False):  # samedi
        assert due_alerts(0) == {"ignore": "hors heures ouvrées"}
    with time_machine.travel(datetime(2027, 1, 11, 9, 30, tzinfo=PARIS), tick=False):  # lundi
        assert due_alerts(0) == {"envoyees": 1}


def test_notification_windows(team):
    hugo, zoe = team
    client = Client()
    client.force_login(hugo)
    start = client.get(ALERTS).json()
    assert start["dossiers"] == [] and "dossiers_last" in start

    mine = ArrivalFactory(created_by=hugo)
    alerts.raise_alert(mine, K.DECLARATION)  # déclaré par lui : pas de notification
    other = ArrivalFactory(given_name="Léa", surname="Arrive")
    alerts.raise_alert(other, K.DECLARATION)
    for_zoe = DepartureFactory(assignee=zoe, effective_date=date.today())
    alerts.raise_alert(for_zoe, K.FIN_CONTRAT)  # affecté à Zoé : pas pour Hugo
    data = client.get(ALERTS, {"dossiers_apres": start["dossiers_last"]}).json()
    assert [d["title"] for d in data["dossiers"]] == [
        f"Arrivée à préparer : Léa Arrive le {other.effective_date:%d/%m/%Y}"
    ]
    assert data["dossiers"][0]["url"] == reverse("onboarding:detail", args=[other.pk])
    assert data["dossiers_last"] == MovementAlert.objects.order_by("-pk").first().pk
    again = client.get(ALERTS, {"dossiers_apres": data["dossiers_last"]}).json()
    assert again["dossiers"] == []


def test_alerte_le_jour_d_une_etape_differee(team):
    hugo, zoe = team
    movement = DepartureFactory(effective_date=date(2027, 1, 29), assignee=zoe)
    services.sync_steps(movement)
    alerts.send_due_alerts(date(2027, 1, 29))  # fin du contrat
    assert alerts.send_due_alerts(date(2027, 4, 28)) == 0
    assert alerts.send_due_alerts(date(2027, 4, 29)) == 1
    mail = mails().last()
    assert mail.to_addresses == [zoe.email]
    assert mail.subject == (
        f"[ITSM] À faire : Supprimer la boîte partagée (M+3) ({movement.person_name})"
    )
    assert "Étape prévue à partir du 29/04/2027." in mail.body_text
    assert alerts.send_due_alerts(date(2027, 4, 30)) == 0  # une seule fois

    client = Client()
    client.force_login(zoe)
    data = client.get(ALERTS, {"dossiers_apres": 0}).json()
    assert data["dossiers"][-1]["title"].startswith("À faire : Supprimer la boîte partagée")
