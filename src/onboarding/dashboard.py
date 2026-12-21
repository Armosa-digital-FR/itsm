"""Section « Arrivées et départs » de l'accueil des techniciens (FR-096)."""

from datetime import timedelta

from django.utils import timezone

from . import services
from .views import _with_progress

HORIZON_DAYS = 14


def onboarding_dashboard(request) -> dict:
    """Dossiers ouverts dont l'échéance tombe dans les deux semaines (ou est dépassée)."""
    limit = timezone.localdate() + timedelta(days=HORIZON_DAYS)
    open_movements = services.open_movements()
    soon = [
        m
        for m in _with_progress(open_movements.order_by("effective_date", "pk"))
        if m.due_date <= limit
    ]
    return {"movements": soon[:10], "open_count": open_movements.count(), "horizon": HORIZON_DAYS}
