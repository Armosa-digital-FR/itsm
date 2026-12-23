"""Gestion de parc : équipements, licences, historique (data-model, module inventory)."""

import re

from django.conf import settings
from django.core.validators import MinValueValidator, RegexValidator
from django.db import models
from django.utils import timezone

from directory.models import DirectoryUser, Site, Subsidiary

# Numéros de série non significatifs : exclus du rapprochement et de l'unicité (research R9).
GENERIC_SERIALS = frozenset(
    {
        "",
        "0",
        "TOBEFILLEDBYO.E.M.",
        "DEFAULTSTRING",
        "SYSTEMSERIALNUMBER",
        "NONE",
        "N/A",
        "NA",
        "UNKNOWN",
        "123456789",
        "0123456789",
        "CHASSISSERIALNUMBER",
    }
)


def normalize_serial(value: str | None) -> str:
    return re.sub(r"\s+", "", value or "").upper()


def normalize_teamviewer_id(value: str | None) -> str:
    return re.sub(r"\s+", "", value or "")


def is_generic_serial(value: str | None) -> bool:
    return normalize_serial(value) in GENERIC_SERIALS


class EquipmentType(models.Model):
    name = models.CharField("nom", max_length=100, unique=True)
    is_active = models.BooleanField("actif", default=True)

    class Meta:
        verbose_name = "type d'équipement"
        verbose_name_plural = "types d'équipement"
        ordering = ["name"]

    def __str__(self) -> str:
        return self.name


class Equipment(models.Model):
    class Source(models.TextChoices):
        INTUNE = "intune", "Intune"
        MANUEL = "manuel", "Saisie manuelle"

    class Status(models.TextChoices):
        STOCK = "stock", "En stock"
        EN_UTILISATION = "en_utilisation", "En utilisation"

    class Ownership(models.TextChoices):
        SOCIETE = "societe", "Société"
        PERSONNEL = "personnel", "Personnel"

    # Champs alimentés par Intune, en lecture seule dans l'ITSM quand source = intune (FR-062).
    INTUNE_FIELDS = (
        "name",
        "manufacturer",
        "model",
        "serial_number",
        "os",
        "os_version",
        "intune_id",
        "intune_primary_user",
        "intune_last_sync_at",
        "intune_enrolled_at",
    )

    type = models.ForeignKey(EquipmentType, on_delete=models.PROTECT, verbose_name="type")
    source = models.CharField(
        "source", max_length=10, choices=Source.choices, default=Source.MANUEL
    )
    # Saisie manuelle : la référence X3 ; Intune : le nom de l'appareil (deviceName).
    name = models.CharField("nom", max_length=255)
    x3_reference = models.CharField(
        "référence X3",
        max_length=100,
        blank=True,
        db_index=True,
        help_text="Référence de l'équipement dans Sage X3 ; gardée quand Intune reprend "
        "l'appareil.",
    )
    manufacturer = models.CharField("fabricant", max_length=255, blank=True)
    model = models.CharField("modèle", max_length=255, blank=True)
    serial_number = models.CharField("numéro de série", max_length=255, blank=True, db_index=True)
    os = models.CharField("système", max_length=100, blank=True)
    os_version = models.CharField("version du système", max_length=100, blank=True)
    intune_id = models.UUIDField("identifiant Intune", null=True, blank=True, unique=True)
    intune_primary_user = models.ForeignKey(
        DirectoryUser,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="+",
        verbose_name="utilisateur principal Intune",
    )
    intune_last_sync_at = models.DateTimeField("dernière synchro Intune", null=True, blank=True)
    intune_enrolled_at = models.DateTimeField("inscrit dans Intune le", null=True, blank=True)
    intune_removed_at = models.DateTimeField("retiré d'Intune le", null=True, blank=True)
    site = models.ForeignKey(Site, on_delete=models.PROTECT, verbose_name="site")
    status = models.CharField("statut", max_length=20, choices=Status.choices, default=Status.STOCK)
    assigned_to = models.ForeignKey(
        DirectoryUser,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="equipment",
        verbose_name="affecté à",
    )
    teamviewer_id = models.CharField(
        "identifiant TeamViewer",
        max_length=10,
        blank=True,
        validators=[
            RegexValidator(r"^\d{9,10}$", "L'identifiant TeamViewer compte 9 ou 10 chiffres.")
        ],
        help_text="9 ou 10 chiffres, espaces ignorés (TeamViewer s'utilise hors de l'ITSM).",
    )
    purchase_date = models.DateField("date d'achat", null=True, blank=True)
    warranty_end = models.DateField("fin de garantie", null=True, blank=True)
    # Renouvellement (FR-066a) : propriété, mise en service, prix d'achat, IMEI, à vendre.
    intune_owner_type = models.CharField(
        "propriété dans Intune", max_length=20, blank=True, editable=False
    )
    ownership = models.CharField(
        "propriété",
        max_length=10,
        choices=Ownership.choices,
        blank=True,
        help_text="Vide : société (la propriété indiquée par Intune n'est pas reprise).",
    )
    renewal_from = models.DateField(
        "date de mise en service",
        null=True,
        blank=True,
        help_text="Vide : inscription Intune, sinon date d'achat (FR-066a).",
    )
    purchase_price = models.DecimalField(
        "prix d'achat (€)", max_digits=10, decimal_places=2, null=True, blank=True
    )
    imei = models.CharField("IMEI", max_length=20, blank=True, db_index=True)
    for_sale = models.BooleanField(
        "à vendre", default=False, help_text="PC non rattaché seulement (FR-066e)."
    )
    notes = models.TextField("notes", blank=True)
    created_at = models.DateTimeField("créé le", auto_now_add=True)
    updated_at = models.DateTimeField("modifié le", auto_now=True)

    class Meta:
        verbose_name = "équipement"
        verbose_name_plural = "équipements"
        ordering = ["name"]
        indexes = [
            models.Index(fields=["site", "status"], name="equipment_site_status"),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["serial_number"],
                condition=~models.Q(serial_number__in=sorted(GENERIC_SERIALS)),
                name="equipment_serial_unique",
            )
        ]

    def __str__(self) -> str:
        return self.name

    def save(self, *args, **kwargs):
        self.serial_number = normalize_serial(self.serial_number)
        self.teamviewer_id = normalize_teamviewer_id(self.teamviewer_id)
        super().save(*args, **kwargs)

    @property
    def is_from_intune(self) -> bool:
        return self.source == self.Source.INTUNE

    @property
    def effective_ownership(self) -> str:
        """Propriété saisie dans l'ITSM, sinon société.

        La propriété Intune n'est pas reprise : les téléphones de la société y sont inscrits en
        « personnel » (Portail d'entreprise). Un appareil personnel se marque dans l'ITSM.
        """
        return self.ownership or self.Ownership.SOCIETE

    @property
    def is_personal(self) -> bool:
        return self.effective_ownership == self.Ownership.PERSONNEL

    @property
    def intune_service_date(self):
        """Mise en service Intune : date d'inscription de l'appareil."""
        return timezone.localdate(self.intune_enrolled_at) if self.intune_enrolled_at else None

    @property
    def default_service_date(self):
        """Mise en service par défaut : inscription Intune, sinon date d'achat."""
        return self.intune_service_date or self.purchase_date

    @property
    def renewal_start(self):
        """Mise en service retenue (FR-066a) : saisie dans l'ITSM, sinon celle par défaut."""
        return self.renewal_from or self.default_service_date


class PcProfile(models.Model):
    """Profil PC d'une personne (FR-066) : référentiel avec prix de référence du budget."""

    name = models.CharField("nom", max_length=100, unique=True)
    reference_price = models.DecimalField(
        "prix de référence (€)", max_digits=10, decimal_places=2, null=True, blank=True
    )
    needs_pc = models.BooleanField(
        "prévoit un PC", default=True, help_text="Décoché pour « Pas de PC »."
    )
    is_default = models.BooleanField(
        "par défaut", default=False, help_text="Profil d'une personne pas encore évaluée."
    )
    renewal_cycle_years = models.PositiveSmallIntegerField(
        "cycle de renouvellement (années)",
        default=3,
        validators=[MinValueValidator(1)],
        help_text="Renouvellement = année de mise en service + cycle (FR-066b).",
    )
    order = models.PositiveSmallIntegerField("ordre", default=0)
    is_active = models.BooleanField("actif", default=True)

    class Meta:
        verbose_name = "profil PC"
        verbose_name_plural = "profils PC"
        ordering = ["order", "name"]

    def __str__(self) -> str:
        return self.name

    def save(self, *args, **kwargs):
        super().save(*args, **kwargs)
        if self.is_default:  # un seul profil par défaut
            PcProfile.objects.exclude(pk=self.pk).filter(is_default=True).update(is_default=False)

    @classmethod
    def default(cls) -> "PcProfile | None":
        return cls.objects.filter(is_default=True).first()


class PhoneType(models.Model):
    """Type de téléphone (FR-066) : prix de référence et fabricants reconnus."""

    name = models.CharField("nom", max_length=100, unique=True)
    reference_price = models.DecimalField(
        "prix de référence (€)", max_digits=10, decimal_places=2, null=True, blank=True
    )
    manufacturers = models.CharField(
        "fabricants",
        max_length=255,
        blank=True,
        help_text="Fabricants Intune reconnus, séparés par des virgules (ex. « Apple »).",
    )
    renewal_cycle_years = models.PositiveSmallIntegerField(
        "cycle de renouvellement (années)",
        default=3,
        validators=[MinValueValidator(1)],
        help_text="Renouvellement = année de mise en service + cycle (FR-066b).",
    )
    order = models.PositiveSmallIntegerField("ordre", default=0)
    is_active = models.BooleanField("actif", default=True)

    class Meta:
        verbose_name = "type de téléphone"
        verbose_name_plural = "types de téléphone"
        ordering = ["order", "name"]

    def __str__(self) -> str:
        return self.name

    def matches(self, manufacturer: str) -> bool:
        names = {m.strip().lower() for m in self.manufacturers.split(",") if m.strip()}
        return (manufacturer or "").strip().lower() in names


class PersonEquipmentPlan(models.Model):
    """Équipement prévu pour une personne de l'annuaire (FR-066).

    Absent = profil par défaut (« À vérifier ») et besoin de téléphone « À vérifier ».
    """

    class PhoneNeed(models.TextChoices):
        OUI = "oui", "Oui"
        NON = "non", "Non"
        A_VERIFIER = "a_verifier", "À vérifier"

    person = models.OneToOneField(
        DirectoryUser,
        on_delete=models.CASCADE,
        related_name="equipment_plan",
        verbose_name="personne",
    )
    pc_profile = models.ForeignKey(
        PcProfile, on_delete=models.PROTECT, null=True, blank=True, verbose_name="profil PC"
    )
    phone_need = models.CharField(
        "besoin de téléphone",
        max_length=10,
        choices=PhoneNeed.choices,
        default=PhoneNeed.A_VERIFIER,
    )
    phone_type = models.ForeignKey(
        PhoneType,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        verbose_name="type de téléphone",
    )
    notes = models.TextField("remarques", blank=True)
    excluded = models.BooleanField(
        "hors parc",
        default=False,
        help_text="Compte partagé, salle ou service : exclu du renouvellement.",
    )
    updated_at = models.DateTimeField("modifié le", auto_now=True)

    class Meta:
        verbose_name = "équipement prévu"
        verbose_name_plural = "équipements prévus"

    def __str__(self) -> str:
        return f"{self.person} · {self.pc_profile or 'profil à définir'}"


class Licence(models.Model):
    name = models.CharField("nom", max_length=255)
    vendor = models.CharField("éditeur", max_length=255, blank=True)
    seats = models.PositiveIntegerField("nombre de postes", validators=[MinValueValidator(1)])
    expires_at = models.DateField("expiration", null=True, blank=True)
    assigned_users = models.ManyToManyField(
        DirectoryUser, blank=True, related_name="licences", verbose_name="utilisateurs"
    )
    assigned_equipment = models.ManyToManyField(
        Equipment, blank=True, related_name="licences", verbose_name="équipements"
    )
    subsidiary = models.ForeignKey(
        Subsidiary, on_delete=models.SET_NULL, null=True, blank=True, verbose_name="entité"
    )
    notes = models.TextField(
        "notes", blank=True, help_text="Ne jamais saisir de clé de licence (constitution II)."
    )
    # Licence Microsoft 365 synchronisée depuis Graph (FR-064a) : postes et utilisateurs suivent
    # le tenant ; vide pour une licence saisie à la main.
    microsoft_sku_id = models.UUIDField(
        "identifiant de produit Microsoft", null=True, blank=True, unique=True, editable=False
    )
    microsoft_part_number = models.CharField(
        "référence Microsoft", max_length=100, blank=True, editable=False
    )
    created_at = models.DateTimeField("créée le", auto_now_add=True)
    updated_at = models.DateTimeField("modifiée le", auto_now=True)

    class Meta:
        verbose_name = "licence"
        verbose_name_plural = "licences"
        ordering = ["name"]

    def __str__(self) -> str:
        return self.name

    @property
    def is_microsoft(self) -> bool:
        return self.microsoft_sku_id is not None


class EquipmentEvent(models.Model):
    class Kind(models.TextChoices):
        CREATION = "creation", "Création"
        AFFECTATION = "affectation", "Affectation"
        SITE = "site", "Site"
        STATUT = "statut", "Statut"
        RAPPROCHEMENT_INTUNE = "rapprochement_intune", "Rapprochement Intune"
        RETRAIT_INTUNE = "retrait_intune", "Retrait d'Intune"
        RETOUR_INTUNE = "retour_intune", "Retour dans Intune"
        MODIFICATION = "modification", "Modification"

    equipment = models.ForeignKey(
        Equipment, on_delete=models.CASCADE, null=True, blank=True, related_name="events"
    )
    licence = models.ForeignKey(
        Licence, on_delete=models.CASCADE, null=True, blank=True, related_name="events"
    )
    at = models.DateTimeField("date", default=timezone.now, db_index=True)
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        verbose_name="auteur",
    )
    kind = models.CharField("type", max_length=30, choices=Kind.choices)
    old_value = models.CharField("ancienne valeur", max_length=500, blank=True)
    new_value = models.CharField("nouvelle valeur", max_length=500, blank=True)
    data = models.JSONField("détails", default=dict, blank=True)

    class Meta:
        verbose_name = "événement de parc"
        verbose_name_plural = "événements de parc"
        ordering = ["at", "id"]

    def __str__(self) -> str:
        return f"{self.get_kind_display()} · {self.equipment or self.licence}"
