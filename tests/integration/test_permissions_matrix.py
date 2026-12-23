"""Matrice des permissions (T098, FR-070, constitution II).

Toutes les routes de l'application sont découvertes automatiquement : une route ajoutée
sans contrôle d'accès fait échouer ce test.
"""

import pytest
from django.core.files.base import ContentFile
from django.test import Client
from django.urls import URLPattern, URLResolver, get_resolver, reverse
from django.utils import timezone

from helpdesk.models import Attachment, TimeEntry
from onboarding.services import add_step
from tests.factories import (
    AccountFactory,
    ArrivalFactory,
    DirectoryUserFactory,
    EquipmentFactory,
    LicenceFactory,
    TicketFactory,
)

pytestmark = pytest.mark.django_db

PUBLIC = {"core:login", "core:dev_login", "core:access_denied", "core:logout", "core:healthz"}
# Routes applicatives réservées aux administrateurs (technicien : 403).
ADMIN_ONLY = {"inventory:renewal_import"}
# Routes ouvertes au rôle RH (FR-090) ; toutes les autres lui répondent 403.
HR_ALLOWED = {
    "core:home",  # redirige vers les arrivées et départs
    "directory:search",  # choix du N+1 ou de l'employé qui part
    "onboarding:list",
    "onboarding:arrival_new",
    "onboarding:departure_new",
    "onboarding:detail",
    "onboarding:edit",
    "onboarding:cancel",
}


def app_routes():
    """(nom qualifié, motif) de chaque route applicative (hors admin et OIDC)."""

    def walk(patterns, namespace=""):
        for pattern in patterns:
            if isinstance(pattern, URLResolver):
                if pattern.namespace == "admin" or "oidc" in str(pattern.pattern):
                    continue
                yield from walk(pattern.url_patterns, pattern.namespace or namespace)
            elif isinstance(pattern, URLPattern) and pattern.name:
                yield f"{namespace}:{pattern.name}", str(pattern.pattern)

    return sorted(set(walk(get_resolver().url_patterns)))


# Liens signés envoyés au demandeur, sans compte (contrôlés dans test_cloture_demandeur.py).
SIGNED_LINKS = {"helpdesk:requester_close"}
ROUTES = [r for r in app_routes() if r[0] not in PUBLIC | SIGNED_LINKS]


@pytest.fixture
def objects():
    ticket = TicketFactory()
    attachment = Attachment(ticket=ticket, filename="a.txt", size=1)
    attachment.file.save("a.txt", ContentFile(b"a"), save=True)

    def entry():
        return TimeEntry.objects.create(
            ticket=ticket, technician=AccountFactory(), date=timezone.localdate(), minutes=5
        ).pk

    movement = ArrivalFactory()
    step = add_step(movement, "Étape")

    return {
        "number": ticket.number,
        "step_pk": step.pk,
        "entra_id": DirectoryUserFactory().entra_id,
        "pk": {
            "helpdesk:attachment": attachment.pk,
            "inventory:equipment_detail": EquipmentFactory().pk,
            "inventory:equipment_assign": EquipmentFactory().pk,
            "inventory:equipment_for_sale": EquipmentFactory().pk,
            "inventory:equipment_delete": EquipmentFactory().pk,
            "inventory:licence_detail": LicenceFactory().pk,
            "inventory:licence_people": LicenceFactory().pk,
            "helpdesk:time_entry_edit": entry(),
            "helpdesk:time_entry_delete": entry(),
            **{
                f"onboarding:{name}": movement.pk
                for name in (
                    "detail",
                    "edit",
                    "cancel",
                    "assign",
                    "step_add",
                    "step_toggle",
                    "step_delete",
                )
            },
        },
    }


def url_for(name: str, pattern: str, objects) -> str:
    kwargs = {}
    if "<int:number>" in pattern:
        kwargs["number"] = objects["number"]
    if "<uuid:entra_id>" in pattern:
        kwargs["entra_id"] = objects["entra_id"]
    if "<str:kind>" in pattern:
        kwargs["kind"] = "tool"
    if "<int:pk>" in pattern:
        kwargs["pk"] = objects["pk"][name]
    if "<int:step_pk>" in pattern:
        kwargs["step_pk"] = objects["step_pk"]
    return reverse(name, kwargs=kwargs or None)


def logged(**traits) -> Client:
    client = Client()
    client.force_login(AccountFactory(**traits))
    return client


def test_toutes_les_routes_sont_couvertes():
    names = {name for name, _ in ROUTES}
    assert {
        "core:home",
        "helpdesk:ticket_list",
        "inventory:equipment_list",
        "helpdesk:ticket_remote",
        "helpdesk:knowledge",
    } <= names
    assert len(ROUTES) >= 29


@pytest.mark.parametrize("name,pattern", ROUTES)
def test_anonyme_redirige_vers_la_connexion(name, pattern, objects):
    for method in ("get", "post"):
        response = getattr(Client(), method)(url_for(name, pattern, objects))
        assert response.status_code == 302, (name, method)
        assert response["Location"].startswith("/connexion/"), (name, method)


@pytest.mark.parametrize("name,pattern", ROUTES)
def test_sans_role_refuse(name, pattern, objects):
    client = logged(no_role=True)
    for method in ("get", "post"):
        assert getattr(client, method)(url_for(name, pattern, objects)).status_code == 403


@pytest.mark.parametrize("name,pattern", ROUTES)
@pytest.mark.parametrize("traits", [{}, {"admin": True}], ids=["technicien", "administrateur"])
def test_technicien_et_administrateur_acceptes(name, pattern, objects, traits):
    response = logged(**traits).get(url_for(name, pattern, objects))
    # 405 : route en POST seul ; 302 : redirection applicative (jamais vers la connexion).
    # 403 n'est admis que pour les corrections de temps : réservées à l'auteur de la saisie.
    allowed = (200, 302, 405, 403) if name.startswith("helpdesk:time_entry") else (200, 302, 405)
    if name in ADMIN_ONLY and not traits:
        allowed = (403,)
    assert response.status_code in allowed, name
    if response.status_code == 302:
        assert not response["Location"].startswith("/connexion/"), name


@pytest.mark.parametrize("name,pattern", ROUTES)
def test_rh_limite_aux_arrivees_et_departs(name, pattern, objects):
    client = logged(hr=True)
    url = url_for(name, pattern, objects)
    if name not in HR_ALLOWED:
        for method in ("get", "post"):
            assert getattr(client, method)(url).status_code == 403, (name, method)
        return
    response = client.get(url)
    assert response.status_code in (200, 302, 405), name
    if response.status_code == 302:
        assert not response["Location"].startswith("/connexion/"), name


@pytest.mark.parametrize("name", sorted(ADMIN_ONLY))
def test_routes_applicatives_reservees_aux_administrateurs(name):
    for method in ("get", "post"):
        assert getattr(logged(), method)(reverse(name)).status_code == 403
    assert logged(admin=True).get(reverse(name)).status_code == 200


ADMIN_ROUTES = [
    "admin:index",
    "admin:directory_syncrun_changelist",
    "admin:helpdesk_category_changelist",
    "admin:core_auditentry_changelist",
]


@pytest.mark.parametrize("name", ADMIN_ROUTES)
def test_admin_reservee_au_role_administrateur(name):
    assert Client().get(reverse(name)).status_code == 302
    assert logged(no_role=True).get(reverse(name)).status_code == 403
    assert logged().get(reverse(name)).status_code == 403
    assert logged(admin=True).get(reverse(name)).status_code == 200


def test_routes_publiques():
    client = Client()
    assert client.get(reverse("core:login")).status_code == 200
    assert client.get(reverse("core:access_denied")).status_code == 403
    assert client.get(reverse("core:dev_login")).status_code == 404  # hors mode debug
    assert client.get(reverse("core:logout")).status_code == 405  # déconnexion en POST
