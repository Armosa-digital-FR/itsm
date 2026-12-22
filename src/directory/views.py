"""Vues de l'annuaire : fiche personne (FR-065)."""

from django.core.exceptions import ValidationError
from django.core.validators import validate_email
from django.db.models import Q
from django.shortcuts import get_object_or_404, render

from core.auth import onboarding_required, technician_required

from .models import DirectoryUser
from .registry import person_blocks


@technician_required
def person_detail(request, entra_id):
    person = get_object_or_404(
        DirectoryUser.objects.select_related("subsidiary", "site", "manager"), entra_id=entra_id
    )
    blocks = [
        {"template": block.template, "context": block.context(person)} for block in person_blocks
    ]
    return render(request, "directory/person.html", {"person": person, "blocks": blocks})


SEARCH_LIMIT = 10


@onboarding_required
def directory_search(request):
    """Recherche d'une personne (demandeur FR-014, N+1 ou employé qui part FR-091) : 10
    utilisateurs actifs max, 2 caractères min. Ouverte aux RH pour les arrivées et départs."""
    target = request.GET.get("target", "requester")
    if target == "cc":
        return _cc_search(request)
    query = (request.GET.get("q") or "").strip()
    people = []
    if len(query) >= 2:
        people = _matching(query)[:SEARCH_LIMIT]
    return render(
        request,
        "directory/partials/search_results.html",
        {"people": people, "query": query, "target": target},
    )


def _matching(query: str):
    return (
        DirectoryUser.objects.filter(is_active=True)
        .filter(Q(display_name__icontains=query) | Q(email__icontains=query))
        .select_related("subsidiary", "site")
        .order_by("display_name")
    )


def _cc_search(request):
    """Personnes à mettre en copie d'une réponse (FR-014h) : annuaire, ou adresse tapée."""
    query = (request.GET.get("cc_q") or "").strip()
    people = list(_matching(query).exclude(email="")[:SEARCH_LIMIT]) if len(query) >= 2 else []
    typed = ""
    try:
        validate_email(query)
        typed = query.lower()
    except ValidationError:
        pass
    if typed and any(p.email.lower() == typed for p in people):
        typed = ""
    return render(
        request,
        "directory/partials/cc_results.html",
        {"people": people, "query": query, "typed": typed},
    )
