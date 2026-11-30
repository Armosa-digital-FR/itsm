"""Récupération d'une image distante pour l'éditeur enrichi (FR-014c).

Un contenu collé depuis un autre site (ex. une description Atera) ne contient que l'adresse de
ses images, que le navigateur n'a pas le droit de lire (CORS). Le serveur la télécharge à sa
place, comme le ferait Teams. Garde-fous contre la falsification de requêtes côté serveur
(SSRF) :
- http(s) uniquement, ports standard, sans identifiants dans l'adresse ;
- l'hôte doit se résoudre uniquement vers des adresses publiques, et l'adresse réellement
  jointe est vérifiée de nouveau (changement de DNS entre-temps) ;
- redirections suivies une à une (3 au plus), chacune revérifiée ;
- délai et taille bornés ; seul un PNG, JPEG, GIF ou WebP valide est renvoyé. Le format est
  reconnu au contenu du fichier, pas au type annoncé : un stockage comme Azure Blob (images
  d'Atera) sert souvent ses images en `application/octet-stream`.
"""

import ipaddress
import socket
from dataclasses import dataclass
from urllib.parse import urljoin, urlsplit

import httpx

from helpdesk.services.rich_text import IMAGE_TYPES, MAX_IMAGE_BYTES, _valid_image

TIMEOUT = httpx.Timeout(10.0)
MAX_REDIRECTS = 3
PORTS = {"http": 80, "https": 443}
USER_AGENT = "ITSM-Armosa/1.0 (pasted image)"  # en-tête HTTP : ASCII uniquement


class RemoteImageError(Exception):
    """Image impossible à récupérer ; le message est destiné à l'utilisateur."""


@dataclass
class RemoteImage:
    content_type: str
    content: bytes


def _resolve(host: str, port: int) -> list[str]:
    return [info[4][0] for info in socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)]


def _public(address: str) -> bool:
    ip = ipaddress.ip_address(address.split("%")[0])
    if ip.version == 6 and ip.ipv4_mapped:
        ip = ip.ipv4_mapped
    return ip.is_global and not ip.is_multicast


def _check_url(url: str) -> None:
    parts = urlsplit(url)
    if parts.scheme not in PORTS or not parts.hostname:
        raise RemoteImageError("adresse non prise en charge")
    if parts.username or parts.password:
        raise RemoteImageError("adresse non prise en charge")
    try:
        port = parts.port or PORTS[parts.scheme]
    except ValueError as exc:
        raise RemoteImageError("adresse non prise en charge") from exc
    if port != PORTS[parts.scheme]:
        raise RemoteImageError("port non autorisé")
    try:
        addresses = _resolve(parts.hostname, port)
    except (OSError, UnicodeError) as exc:
        raise RemoteImageError("site introuvable") from exc
    if not addresses or not all(_public(a) for a in addresses):
        raise RemoteImageError("adresse interne refusée")


def _peer(response: httpx.Response) -> str | None:
    stream = response.extensions.get("network_stream")
    peer = stream.get_extra_info("server_addr") if stream is not None else None
    return peer[0] if peer else None


def _sniff(content: bytes) -> str | None:
    """Type de l'image d'après sa signature binaire, ou None."""
    return next((t for t in IMAGE_TYPES if _valid_image(t, content)), None)


def fetch(url: str, client: httpx.Client | None = None) -> RemoteImage:
    """Télécharge l'image ; lève RemoteImageError si elle est refusée ou inaccessible."""
    own = client is None
    client = client or httpx.Client(timeout=TIMEOUT, headers={"User-Agent": USER_AGENT})
    try:
        for _ in range(MAX_REDIRECTS + 1):
            _check_url(url)
            with client.stream("GET", url, follow_redirects=False) as response:
                peer = _peer(response)
                if peer is not None and not _public(peer):
                    raise RemoteImageError("adresse interne refusée")
                if response.is_redirect and "location" in response.headers:
                    url = urljoin(url, response.headers["location"])
                    continue
                if response.status_code in (401, 403):
                    raise RemoteImageError("image protégée (connexion requise)")
                if response.status_code != 200:
                    raise RemoteImageError(f"image inaccessible (erreur {response.status_code})")
                declared = response.headers.get("content-type", "").lower()
                if declared.startswith(("text/", "application/json")):  # page de connexion…
                    raise RemoteImageError("ce n'est pas une image PNG, JPEG, GIF ou WebP")
                content = b""
                for chunk in response.iter_bytes():
                    content += chunk
                    if len(content) > MAX_IMAGE_BYTES:
                        raise RemoteImageError("image trop lourde (10 Mo maximum)")
                content_type = _sniff(content)
                if content_type is None:
                    raise RemoteImageError("ce n'est pas une image PNG, JPEG, GIF ou WebP")
                return RemoteImage(content_type, content)
        raise RemoteImageError("trop de redirections")
    except httpx.HTTPError as exc:
        raise RemoteImageError("site injoignable") from exc
    finally:
        if own:
            client.close()
