"""Supprime tous les tickets pour repartir d'une base vide (FR-014f).

Sans option, n'affiche qu'un aperçu ; ``--confirm`` supprime réellement. Aucun e-mail n'est
envoyé. Exemple sur Render (onglet Shell du service itsm-web) :

    python manage.py purge_tickets
    python manage.py purge_tickets --confirm
"""

from django.core.management.base import BaseCommand

from helpdesk.models import Ticket
from helpdesk.services.tickets import purge_counts, purge_tickets


class Command(BaseCommand):
    help = "Supprime tous les tickets et le journal des e-mails (aperçu sans --confirm)."

    def add_arguments(self, parser):
        parser.add_argument(
            "--confirm", action="store_true", help="supprimer réellement (sinon : aperçu)"
        )

    def handle(self, *args, confirm=False, **options):
        counts = purge_counts() if not confirm else purge_tickets()
        verb = "Supprimé" if confirm else "Serait supprimé"
        self.stdout.write(f"{verb} :")
        for label, count in counts.items():
            self.stdout.write(f"  {label} : {count}")
        last = Ticket.objects.order_by("-number").values_list("number", flat=True).first()
        self.stdout.write(
            "Annuaire, parc, licences, catalogue, réglages et journal d'audit sont conservés. "
            "Aucun e-mail n'est envoyé."
        )
        if confirm:
            self.stdout.write(self.style.SUCCESS("Purge terminée."))
        else:
            if last:
                self.stdout.write(f"Dernier numéro actuel : {last} (la numérotation continue).")
            self.stdout.write(
                self.style.WARNING("Rien n'a été supprimé : relancez avec --confirm.")
            )
