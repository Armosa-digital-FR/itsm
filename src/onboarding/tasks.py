"""Tâches planifiées des arrivées et départs (contracts/scheduled-jobs.md)."""

from django.utils import timezone
from procrastinate.contrib.django import app

from core.business_time import is_business_time

from .alerts import send_due_alerts


@app.periodic(cron="7 * * * *")
@app.task(name="onboarding.due_alerts", queueing_lock="onboarding.due_alerts")
def due_alerts(timestamp: int) -> dict:
    """Toutes les heures, mais seulement en heures ouvrées : la première heure ouvrée du jour
    prévient des départs arrivés à la fin du contrat et des arrivées proches (FR-098)."""
    if not is_business_time(timezone.now()):
        return {"ignore": "hors heures ouvrées"}
    return {"envoyees": send_due_alerts()}
