"""Image distante d'un contenu collé, téléchargée par le serveur (FR-014c) : garde-fous SSRF."""

import base64

import httpx
import pytest
import respx
from django.urls import reverse

from helpdesk.services import remote_image
from helpdesk.services.remote_image import RemoteImageError, fetch

pytestmark = pytest.mark.django_db
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32
URL = "https://cdn.atera.test/tickets/capture.png"


@pytest.fixture(autouse=True)
def dns(monkeypatch):
    """Résolution simulée : *.test public, sauf les noms qui désignent un réseau interne."""
    table = {
        "cdn.atera.test": ["151.101.1.10"],
        "interne.test": ["10.0.0.5"],
        "boucle.test": ["127.0.0.1"],
        "mixte.test": ["151.101.1.11", "192.168.1.2"],
        "mappee.test": ["::ffff:127.0.0.1"],
        "metadata.test": ["169.254.169.254"],
    }

    def resolve(host, port):
        if host not in table:
            raise OSError("inconnu")
        return table[host]

    monkeypatch.setattr(remote_image, "_resolve", resolve)


def client():
    return httpx.Client()


@respx.mock
def test_image_publique():
    respx.get(URL).respond(200, content=PNG, headers={"Content-Type": "image/png"})
    image = fetch(URL, client())
    assert image.content_type == "image/png" and image.content == PNG


@respx.mock
@pytest.mark.parametrize("declared", ["application/octet-stream", "", "image/jpeg"])
def test_format_reconnu_au_contenu(declared):
    """Azure Blob (images d'Atera) sert ses PNG en application/octet-stream."""
    headers = {"Content-Type": declared} if declared else {}
    respx.get(URL).respond(200, content=PNG, headers=headers)
    image = fetch(URL, client())
    assert image.content_type == "image/png" and image.content == PNG


@pytest.mark.parametrize(
    "url,message",
    [
        ("file:///etc/passwd", "adresse non prise en charge"),
        ("ftp://cdn.atera.test/a.png", "adresse non prise en charge"),
        ("https://user:pw@cdn.atera.test/a.png", "adresse non prise en charge"),
        ("https://cdn.atera.test:8443/a.png", "port non autorisé"),
        ("http://interne.test/a.png", "adresse interne refusée"),
        ("http://boucle.test/a.png", "adresse interne refusée"),
        ("http://mixte.test/a.png", "adresse interne refusée"),
        ("http://mappee.test/a.png", "adresse interne refusée"),
        ("http://metadata.test/latest/", "adresse interne refusée"),
        ("http://inconnu.test/a.png", "site introuvable"),
    ],
)
def test_adresses_refusees(url, message):
    with respx.mock(assert_all_called=False) as mock:
        route = mock.route().respond(200, content=PNG, headers={"Content-Type": "image/png"})
        with pytest.raises(RemoteImageError, match=message):
            fetch(url, client())
        assert not route.called  # aucune requête envoyée


@respx.mock
def test_redirection_revérifiee():
    respx.get(URL).respond(302, headers={"Location": "http://interne.test/secret.png"})
    internal = respx.get("http://interne.test/secret.png").respond(200, content=PNG)
    with pytest.raises(RemoteImageError, match="adresse interne refusée"):
        fetch(URL, client())
    assert not internal.called

    respx.get("https://cdn.atera.test/boucle").respond(302, headers={"Location": "/boucle"})
    with pytest.raises(RemoteImageError, match="trop de redirections"):
        fetch("https://cdn.atera.test/boucle", client())


@respx.mock
def test_redirection_publique_suivie():
    respx.get(URL).respond(302, headers={"Location": "/signee/capture.png?sig=1"})
    respx.get("https://cdn.atera.test/signee/capture.png?sig=1").respond(
        200, content=PNG, headers={"Content-Type": "image/png"}
    )
    assert fetch(URL, client()).content == PNG


@respx.mock
@pytest.mark.parametrize(
    "status,content,content_type,message",
    [
        (403, b"", "text/html", "image protégée"),
        (404, b"", "text/html", "erreur 404"),
        (200, b"<html>connexion</html>", "text/html", "pas une image"),
        (200, b"<svg/>", "image/svg+xml", "pas une image"),
        (200, b"faux png", "image/png", "pas une image"),
        (200, PNG + b"\x00" * (10 * 1024 * 1024), "image/png", "trop lourde"),
    ],
)
def test_reponses_refusees(status, content, content_type, message):
    respx.get(URL).respond(status, content=content, headers={"Content-Type": content_type})
    with pytest.raises(RemoteImageError, match=message):
        fetch(URL, client())


@respx.mock
def test_site_injoignable():
    respx.get(URL).mock(side_effect=httpx.ConnectTimeout("délai"))
    with pytest.raises(RemoteImageError, match="site injoignable"):
        fetch(URL, client())


def test_adresse_jointe_verifiee(monkeypatch):
    """Si le DNS change entre la vérification et la connexion, l'adresse jointe est refusée."""
    monkeypatch.setattr(remote_image, "_peer", lambda response: "10.0.0.5")
    with respx.mock:
        respx.get(URL).respond(200, content=PNG, headers={"Content-Type": "image/png"})
        with pytest.raises(RemoteImageError, match="adresse interne refusée"):
            fetch(URL, client())


@respx.mock
def test_vue(technician_client):
    respx.get(URL).respond(200, content=PNG, headers={"Content-Type": "image/png"})
    view = reverse("helpdesk:remote_image")
    response = technician_client.post(view, {"url": URL})
    assert response.status_code == 200
    assert response.json() == {
        "data_url": "data:image/png;base64," + base64.b64encode(PNG).decode()
    }

    response = technician_client.post(view, {"url": "http://interne.test/a.png"})
    assert response.status_code == 422 and response.json() == {"error": "adresse interne refusée"}
    assert technician_client.get(view).status_code == 405


def test_vue_reservee_aux_techniciens(no_role_client):
    response = no_role_client.post(reverse("helpdesk:remote_image"), {"url": URL})
    assert response.status_code == 403
