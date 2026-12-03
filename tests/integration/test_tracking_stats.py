"""Statistiques de l'onglet Suivi (FR-037b) : volumes, délais, technicien, répartition."""

from datetime import timedelta

import pytest
from django.urls import reverse
from django.utils import timezone

from helpdesk.models import Ticket, TicketEvent
from helpdesk.services import stats
from tests.factories import (
    AccountFactory,
    CategoryFactory,
    DirectoryUserFactory,
    SubsidiaryFactory,
    TicketFactory,
    ToolFactory,
)

pytestmark = pytest.mark.django_db
S = Ticket.Status


def ago(**kwargs):
    return timezone.now() - timedelta(**kwargs)


@pytest.fixture
def team():
    return {
        "zoe": AccountFactory(directory_user__display_name="Zoé Bonnet"),
        "hugo": AccountFactory(directory_user__display_name="Hugo Girard"),
    }


def resolved(assignee, *, created, ack, resolution, **extra):
    return TicketFactory(
        assignee=assignee,
        status=S.RESOLU,
        created_at=created,
        acknowledged_at=created + timedelta(minutes=ack),
        ack_business_minutes=ack,
        resolved_at=created + timedelta(minutes=resolution),
        resolution_business_minutes=resolution,
        **extra,
    )


def test_vue_d_ensemble(team):
    zoe, hugo = team["zoe"], team["hugo"]
    resolved(zoe, created=ago(days=3), ack=10, resolution=60)
    resolved(zoe, created=ago(days=4), ack=30, resolution=120)
    late = resolved(
        hugo,
        created=ago(days=5),
        ack=200,
        resolution=900,
        resolution_kind=Ticket.ResolutionKind.SANS_REPONSE,
    )
    TicketFactory(created_at=ago(days=1))  # ouvert, non affecté
    TicketFactory(created_at=ago(days=2), assignee=hugo, status=S.ATTENTE_REPONSE)
    TicketFactory(created_at=ago(days=45))  # période précédente
    TicketEvent.objects.create(
        ticket=late, kind="statut", old_value="Résolu", new_value="Pris en compte"
    )
    TicketEvent.objects.create(ticket=late, kind="statut", old_value="Résolu", new_value="Fermé")

    o = stats.overview(stats.period(30))
    assert (o["created"], o["created_previous"]) == (5, 1)
    assert o["created_trend"] is None  # moins de 10 tickets avant : pas de pourcentage
    assert (o["resolved"], o["resolved_no_reply"]) == (3, 1)
    assert (o["open"], o["open_unassigned"], o["open_waiting"]) == (3, 2, 1)
    assert o["ack"] == {"avg": 80, "median": 30, "count": 3}
    assert o["resolution"] == {"avg": 360, "median": 120, "count": 3}
    assert (o["reopened"], o["reopen_rate"]) == (1, 33)  # la clôture ne compte pas


def test_tendance():
    for _ in range(10):
        TicketFactory(created_at=ago(days=40))
    for _ in range(15):
        TicketFactory(created_at=ago(days=2))
    assert stats.overview(stats.period(30))["created_trend"] == 50


def test_activite_par_jour_semaine_mois():
    TicketFactory(created_at=ago(days=2), resolved_at=ago(days=1))
    TicketFactory(created_at=ago(days=2))
    days = stats.activity(stats.period(7))
    assert len(days["buckets"]) == 8 and days["unit"] == "jour"
    assert sum(b["created"] for b in days["buckets"]) == 2
    assert sum(b["resolved"] for b in days["buckets"]) == 1
    assert days["peak"] == 2 and max(b["created_pct"] for b in days["buckets"]) == 100
    weeks = stats.activity(stats.period(90))
    assert weeks["unit"] == "semaine" and weeks["buckets"][0]["start"].weekday() == 0
    months = stats.activity(stats.period(365))
    assert months["unit"] == "mois" and len(months["buckets"]) in (12, 13)
    assert months["buckets"][0]["start"].day == 1


def test_par_technicien(team):
    zoe, hugo = team["zoe"], team["hugo"]
    resolved(zoe, created=ago(days=3), ack=10, resolution=60)
    resolved(zoe, created=ago(days=4), ack=30, resolution=120)
    resolved(hugo, created=ago(days=5), ack=200, resolution=900)
    TicketFactory(assignee=hugo, status=S.PRIS_EN_COMPTE, created_at=ago(days=60))
    rows = stats.technicians(stats.period(30))
    assert [(r["name"], r["assigned"], r["resolved"], r["open"], r["share"]) for r in rows] == [
        ("Zoé Bonnet", 2, 2, 0, 67),
        ("Hugo Girard", 1, 1, 1, 33),
    ]
    assert (rows[0]["ack"], rows[0]["resolution"]) == (20, 90)


def test_repartition():
    materiel = CategoryFactory(name="Matériel")
    impression = CategoryFactory(name="Impression", parent=materiel)
    elevage = SubsidiaryFactory(name="Armosa Élevage")
    TicketFactory(category=impression, subsidiary=elevage, tool=ToolFactory(name="Imprimantes"))
    TicketFactory(category=materiel, subsidiary=None, channel=Ticket.Channel.APP)
    TicketFactory(category=None, created_at=ago(days=60))  # hors période
    blocks = {b["title"]: b["rows"] for b in stats.breakdowns(stats.period(30))}
    assert blocks["Par catégorie"] == [
        {"label": "Matériel", "count": 2, "pct": 100, "bar": 100.0}  # sous-catégorie regroupée
    ]
    assert [(r["label"], r["count"]) for r in blocks["Par entité"]] == [
        ("Armosa Élevage", 1),
        ("Sans entité", 1),
    ]
    assert ("Sans outil", 1) in [(r["label"], r["count"]) for r in blocks["Par outil"]]
    assert {r["label"] for r in blocks["Par canal"]} == {"E-mail", "Application"}


def test_autres_au_dela_de_huit_groupes():
    for i in range(10):
        TicketFactory(tool=ToolFactory(name=f"Outil {i}"))
    rows = next(b for b in stats.breakdowns(stats.period(30)) if b["title"] == "Par outil")["rows"]
    assert len(rows) == 8 and rows[-1] == {"label": "Autres", "count": 3, "pct": 30, "bar": 100.0}


def test_demandeurs_les_plus_actifs():
    camille = DirectoryUserFactory(display_name="Camille Martin")
    for _ in range(3):
        TicketFactory(requester=camille)
    TicketFactory()
    top = stats.top_requesters(stats.period(30))
    assert top[0]["name"] == "Camille Martin" and top[0]["count"] == 3


@pytest.mark.parametrize("days", [7, 30, 90, 365])
def test_page(technician_client, team, days):
    resolved(team["zoe"], created=ago(days=3), ack=10, resolution=61)
    response = technician_client.get(reverse("helpdesk:tracking"), {"jours": days})
    content = response.content.decode()
    assert response.status_code == 200
    for title in (
        "Vue d'ensemble",
        "Activité par",
        "Par technicien",
        "Répartition",
        "Délais par priorité",
    ):
        assert title in content
    assert "Zoé Bonnet" in content
    # Valeurs CSS jamais localisées (« 12,5% » serait ignoré par le navigateur).
    assert "height:100%" in content or "height:100.0%" in content
    assert not any(f"height:{n}," in content for n in range(10))
