"""Arrivées et départs d'employés (FR-090 à FR-097).

Les RH déclarent une arrivée ou un départ ; l'ITSM en fait un dossier pour les techniciens,
avec une checklist tirée d'un modèle d'étapes modifiable par les administrateurs.
"""

from datetime import date, timedelta

from django.db import models
from django.utils import timezone

from directory.models import Account, DirectoryUser, Site, Subsidiary
from inventory.models import Licence


class Kind(models.TextChoices):
    ARRIVEE = "arrivee", "Arrivée"
    DEPART = "depart", "Départ"


class Movement(models.Model):
    """Dossier d'arrivée ou de départ d'un employé."""

    Kind = Kind

    kind = models.CharField("type", max_length=10, choices=Kind.choices)
    # Arrivée : la personne n'est pas encore dans l'annuaire.
    given_name = models.CharField("prénom", max_length=150, blank=True)
    surname = models.CharField("nom", max_length=150, blank=True)
    job_title = models.CharField("fonction", max_length=255, blank=True)
    department = models.CharField("département", max_length=255, blank=True)
    subsidiary = models.ForeignKey(
        Subsidiary, on_delete=models.SET_NULL, null=True, blank=True, verbose_name="société"
    )
    site = models.ForeignKey(
        Site, on_delete=models.SET_NULL, null=True, blank=True, verbose_name="rattaché au site de"
    )
    manager = models.ForeignKey(
        DirectoryUser,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="+",
        verbose_name="N+1",
    )
    needs_laptop = models.BooleanField("besoin d'un PC portable", null=True, blank=True)
    needs_screen = models.BooleanField("besoin d'un écran en plus", null=True, blank=True)
    needs_phone = models.BooleanField("besoin d'un téléphone portable", null=True, blank=True)
    personal_phone = models.CharField("téléphone personnel", max_length=30, blank=True)
    personal_email = models.EmailField("e-mail personnel", blank=True)
    licences = models.ManyToManyField(
        Licence, blank=True, related_name="movements", verbose_name="licences"
    )
    chorus_id = models.CharField("identifiant de paie Chorus", max_length=100, blank=True)
    x3_id = models.CharField("identifiant X3", max_length=100, blank=True)
    # Départ : la personne est dans l'annuaire.
    employee = models.ForeignKey(
        DirectoryUser,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="departures",
        verbose_name="employé",
    )
    effective_date = models.DateField(
        "date", help_text="Arrivée : entrée en fonction. Départ : fin du contrat."
    )
    comments = models.TextField("commentaires", blank=True)

    assignee = models.ForeignKey(
        Account,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="movements",
        verbose_name="technicien",
    )
    created_by = models.ForeignKey(
        Account,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="+",
        verbose_name="déclaré par",
    )
    created_at = models.DateTimeField("déclaré le", default=timezone.now, db_index=True)
    updated_at = models.DateTimeField("modifié le", auto_now=True)
    completed_at = models.DateTimeField("terminé le", null=True, blank=True)
    cancelled_at = models.DateTimeField("annulé le", null=True, blank=True)

    class Meta:
        verbose_name = "arrivée ou départ"
        verbose_name_plural = "arrivées et départs"
        ordering = ["effective_date", "pk"]

    def __str__(self) -> str:
        return f"{self.reference} · {self.person_name}"

    @property
    def reference(self) -> str:
        prefix = "A" if self.kind == Kind.ARRIVEE else "D"
        return f"{prefix}-{self.pk:05d}" if self.pk else f"{prefix}-?????"

    @property
    def is_arrival(self) -> bool:
        return self.kind == Kind.ARRIVEE

    @property
    def person_name(self) -> str:
        if self.is_arrival:
            return f"{self.given_name} {self.surname}".strip()
        return str(self.employee) if self.employee_id else ""

    @property
    def date_label(self) -> str:
        return "Entrée en fonction" if self.is_arrival else "Fin du contrat"

    @property
    def due_date(self) -> date:
        """Échéance : le jour d'arrivée ; pour un départ, le lendemain de la fin du contrat."""
        if self.is_arrival:
            return self.effective_date
        return self.effective_date + timedelta(days=1)

    @property
    def is_open(self) -> bool:
        return self.completed_at is None and self.cancelled_at is None

    def steps_locked(self, today: date | None = None) -> bool:
        """Départ : rien ne se fait avant la fin du contrat (FR-095)."""
        today = today or timezone.localdate()
        return not self.is_arrival and today < self.effective_date

    def is_late(self, today: date | None = None) -> bool:
        return self.is_open and (today or timezone.localdate()) > self.due_date

    @property
    def state(self) -> tuple[str, str]:
        """(libellé, classe CSS de l'étiquette)."""
        if self.cancelled_at:
            return "Annulé", "tag-muted"
        if self.completed_at:
            return "Terminé", "tag-success"
        if self.steps_locked():
            return f"À partir du {self.effective_date:%d/%m}", "tag-info"
        if self.is_late():
            return "En retard", "tag-danger"
        return "En cours", ""


class StepTemplate(models.Model):
    """Étape type d'une checklist, modifiable par un administrateur (FR-093)."""

    class Condition(models.TextChoices):
        TOUJOURS = "toujours", "Toujours"
        PC = "pc_portable", "Si un PC portable est demandé"
        ECRAN = "ecran", "Si un écran supplémentaire est demandé"
        TELEPHONE = "telephone", "Si un téléphone portable est demandé"
        CHORUS = "chorus", "Si un identifiant Chorus est renseigné"
        X3 = "x3", "Si un identifiant X3 est renseigné"
        LICENCE = "licence", "Une étape par licence"
        MATERIEL = "materiel", "Une étape par matériel attribué dans le parc"

    kind = models.CharField("dossier", max_length=10, choices=Kind.choices)
    label = models.CharField(
        "intitulé",
        max_length=255,
        help_text="« {licence} » ou « {materiel} » sont remplacés par le nom de la licence ou "
        "du matériel.",
    )
    condition = models.CharField(
        "condition", max_length=20, choices=Condition.choices, default=Condition.TOUJOURS
    )
    order = models.PositiveIntegerField("ordre", default=100)
    is_active = models.BooleanField("active", default=True)

    class Meta:
        verbose_name = "étape type"
        verbose_name_plural = "étapes types (checklists arrivée / départ)"
        ordering = ["kind", "order", "pk"]

    def __str__(self) -> str:
        return self.label


class Step(models.Model):
    """Étape de la checklist d'un dossier."""

    movement = models.ForeignKey(
        Movement, on_delete=models.CASCADE, related_name="steps", verbose_name="dossier"
    )
    # Clé stable : « t<modèle> », « t<modèle>:l<licence> », « t<modèle>:e<équipement> » ou
    # « perso-… » pour une étape ajoutée à la main ; elle sert à resynchroniser la checklist.
    key = models.CharField("clé", max_length=50)
    template = models.ForeignKey(
        StepTemplate, on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )
    label = models.CharField("intitulé", max_length=255)
    order = models.PositiveIntegerField("ordre", default=100)
    done_at = models.DateTimeField("fait le", null=True, blank=True)
    done_by = models.ForeignKey(
        Account,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="+",
        verbose_name="fait par",
    )

    class Meta:
        verbose_name = "étape"
        verbose_name_plural = "étapes"
        ordering = ["order", "pk"]
        constraints = [models.UniqueConstraint(fields=["movement", "key"], name="step_unique_key")]

    def __str__(self) -> str:
        return self.label

    @property
    def is_custom(self) -> bool:
        return self.key.startswith("perso-")


class MovementAlert(models.Model):
    """Alerte envoyée aux techniciens pour un dossier (FR-098) : une seule par type et dossier.

    `sent` est faux pour une alerte seulement notée (ex. départ déclaré après la fin du
    contrat : la déclaration suffit, pas de second e-mail).
    """

    class Kind(models.TextChoices):
        DECLARATION = "declaration", "Dossier déclaré"
        FIN_CONTRAT = "fin_contrat", "Fin du contrat : départ à traiter"
        RAPPEL_ARRIVEE = "rappel_arrivee", "Arrivée proche"

    movement = models.ForeignKey(
        Movement, on_delete=models.CASCADE, related_name="alerts", verbose_name="dossier"
    )
    kind = models.CharField("type", max_length=20, choices=Kind.choices)
    sent = models.BooleanField("envoyée", default=True)
    created_at = models.DateTimeField("le", default=timezone.now)

    class Meta:
        verbose_name = "alerte"
        verbose_name_plural = "alertes"
        ordering = ["pk"]
        constraints = [
            models.UniqueConstraint(fields=["movement", "kind"], name="movement_alert_unique")
        ]

    def __str__(self) -> str:
        return f"{self.movement.reference} · {self.get_kind_display()}"
