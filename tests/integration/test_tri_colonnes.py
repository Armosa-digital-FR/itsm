"""Tri des tableaux par clic sur l'en-tête de colonne (FR-085)."""

import pytest
from django.test import RequestFactory
from django.urls import reverse

from core import sorting
from helpdesk.models import Ticket, TimeEntry
from tests.factories import (
    AccountFactory,
    DirectoryUserFactory,
    EquipmentFactory,
    TicketFactory,
)

pytestmark = pytest.mark.django_db
HX = {"HTTP_HX_REQUEST": "true"}
LIST = reverse("helpdesk:ticket_list")


def titles(response):
    return [t.title for t in response.context["page"]]


@pytest.fixture
def three():
    return [
        TicketFactory(title="éclairage", priority=Ticket.Priority.BASSE),
        TicketFactory(title="Zone wifi", priority=Ticket.Priority.HAUTE),
        TicketFactory(title="Badge", priority=Ticket.Priority.NORMALE),
    ]


def test_tri_par_titre_ascendant_puis_descendant(technician_client, three):
    response = technician_client.get(LIST, {"onglet": "tous", "tri": "titre"})
    assert titles(response) == ["Badge", "éclairage", "Zone wifi"]  # accents et casse ignorés
    response = technician_client.get(LIST, {"onglet": "tous", "tri": "-titre"})
    assert titles(response) == ["Zone wifi", "éclairage", "Badge"]


def test_priorite_haute_d_abord(technician_client, three):
    response = technician_client.get(LIST, {"onglet": "tous", "tri": "priorite"})
    assert titles(response) == ["Zone wifi", "Badge", "éclairage"]


def test_vides_en_fin_dans_les_deux_sens(technician_client):
    zoe = AccountFactory(directory_user__display_name="Zoé")
    alain = AccountFactory(directory_user__display_name="Alain")
    TicketFactory(title="sans", assignee=None)
    TicketFactory(title="zoe", assignee=zoe)
    TicketFactory(title="alain", assignee=alain)
    up = technician_client.get(LIST, {"onglet": "tous", "tri": "assigne"})
    down = technician_client.get(LIST, {"onglet": "tous", "tri": "-assigne"})
    assert titles(up) == ["alain", "zoe", "sans"]
    assert titles(down) == ["zoe", "alain", "sans"]


def test_tri_par_temps_passe(technician_client, technician):
    peu, beaucoup = TicketFactory(title="peu"), TicketFactory(title="beaucoup")
    TicketFactory(title="aucun")
    for ticket, minutes in ((peu, 5), (beaucoup, 90)):
        TimeEntry.objects.create(
            ticket=ticket, technician=technician, date="2026-12-01", minutes=minutes
        )
    response = technician_client.get(LIST, {"onglet": "tous", "tri": "-temps"})
    assert titles(response) == ["beaucoup", "peu", "aucun"]


def test_cle_inconnue_tri_par_defaut(technician_client, three):
    default = titles(technician_client.get(LIST, {"onglet": "tous"}))
    assert titles(technician_client.get(LIST, {"onglet": "tous", "tri": "drop"})) == default
    # « Résolu » n'existe que dans l'onglet Traités.
    assert titles(technician_client.get(LIST, {"onglet": "tous", "tri": "resolu"})) == default


def test_en_tetes_liens_et_aria_sort(technician_client, three):
    content = technician_client.get(
        LIST, {"onglet": "tous", "tri": "titre", "page": "2"}
    ).content.decode()
    assert 'aria-sort="ascending"' in content
    # Second clic sur la colonne triée : descendant ; la page revient à 1.
    assert 'href="?onglet=tous&amp;tri=-titre"' in content
    assert 'href="?onglet=tous&amp;tri=numero"' in content
    assert '<input type="hidden" name="tri" value="titre" id="id_tri">' in content


def test_reponse_htmx_met_a_jour_le_filtre(technician_client, three):
    content = technician_client.get(LIST, {"onglet": "tous", "tri": "-numero"}, **HX)
    assert 'name="tri" id="id_tri" value="-numero" hx-swap-oob="true"' in content.content.decode()


def test_export_suit_le_tri(technician_client, three):
    content = technician_client.get(
        reverse("helpdesk:ticket_export"), {"onglet": "tous", "tri": "titre"}
    ).content.decode()
    rows = [line.split(";")[1] for line in content.splitlines()[1:]]
    assert rows == ["Badge", "éclairage", "Zone wifi"]


def test_demandeur_non_identifie_trie_par_adresse(technician_client):
    TicketFactory(title="b", requester=DirectoryUserFactory(display_name="Bruno"))
    TicketFactory(title="a", requester=None, requester_email="anne@exemple.fr")
    response = technician_client.get(LIST, {"onglet": "tous", "tri": "demandeur"})
    assert titles(response) == ["a", "b"]


def test_parc_tri_par_nom(technician_client):
    for name in ("PC Zoé", "Écran Alex", "imprimante"):
        EquipmentFactory(name=name)
    url = reverse("inventory:equipment_list")
    response = technician_client.get(url, {"tri": "nom"})
    assert [e.name for e in response.context["page"]] == ["Écran Alex", "imprimante", "PC Zoé"]
    response = technician_client.get(url, {"tri": "-nom"})
    assert [e.name for e in response.context["page"]] == ["PC Zoé", "imprimante", "Écran Alex"]
    assert 'aria-sort="descending"' in response.content.decode()


def test_repli_sans_collation_francaise(monkeypatch):
    monkeypatch.setattr(sorting, "_has_french_collation", lambda: False)
    assert type(sorting.text("name")).__name__ == "Lower"


def test_colonne_non_triable():
    request = RequestFactory().get("/", {"tri": "x"})
    columns = [sorting.Column("x", "X")]
    sort = sorting.parse(request, columns)
    assert sort.column is None and sort.value == ""
    assert sorting.headers(request, columns, sort)[0]["url"] == ""
