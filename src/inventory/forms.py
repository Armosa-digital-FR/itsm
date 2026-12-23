"""Formulaires du parc et des licences."""

from django import forms

from directory.models import DirectoryUser, Site, Subsidiary

from .models import (
    Equipment,
    EquipmentType,
    Licence,
    PcProfile,
    PersonEquipmentPlan,
    PhoneType,
    is_generic_serial,
    normalize_serial,
)

DATE = {"widget": forms.DateInput(format="%Y-%m-%d", attrs={"type": "date"})}


class TeamViewerIdField(forms.CharField):
    """Accepte « 123 456 789 » : les espaces sont retirés avant validation."""

    def to_python(self, value):
        return "".join((super().to_python(value) or "").split())

    def widget_attrs(self, widget):
        attrs = super().widget_attrs(widget)
        attrs.pop("maxlength", None)  # « 123 456 789 » doit pouvoir être saisi
        attrs.update({"inputmode": "numeric", "autocomplete": "off"})
        return attrs


def active_sites():
    return Site.objects.filter(is_active=True)


class EquipmentFilterForm(forms.Form):
    q = forms.CharField(
        label="Recherche",
        required=False,
        widget=forms.TextInput(
            attrs={"type": "search", "placeholder": "Nom, n° de série, utilisateur…"}
        ),
    )
    type = forms.ModelChoiceField(
        label="Type",
        required=False,
        empty_label="Tous",
        queryset=EquipmentType.objects.filter(is_active=True),
    )
    status = forms.ChoiceField(
        label="Statut", required=False, choices=[("", "Tous"), *Equipment.Status.choices]
    )
    subsidiary = forms.ModelChoiceField(
        label="Entité",
        required=False,
        empty_label="Toutes",
        queryset=Subsidiary.objects.filter(is_active=True),
    )
    site = forms.ModelChoiceField(
        label="Site", required=False, empty_label="Tous", queryset=active_sites()
    )
    source = forms.ChoiceField(
        label="Source", required=False, choices=[("", "Toutes"), *Equipment.Source.choices]
    )
    retire = forms.BooleanField(label="Retirés d'Intune", required=False)
    tri = forms.CharField(required=False, widget=forms.HiddenInput)  # FR-085


# Renouvellement (FR-066a) : propriété, mise en service, prix d'achat, IMEI, à vendre.
RENEWAL_FIELDS = ("ownership", "renewal_from", "purchase_price", "imei", "for_sale")

# Sections du formulaire d'équipement : champs courts côte à côte, notes en pleine largeur.
FIELD_GROUPS = [
    (
        "Identification",
        ["type", "x3_reference", "manufacturer", "model", "serial_number", "imei"],
    ),
    ("Emplacement et état", ["site", "status", "ownership", "for_sale"]),
    (
        "Mise en service et achat",
        ["renewal_from", "purchase_date", "purchase_price", "warranty_end"],
    ),
    ("Prise en main à distance", ["teamviewer_id"]),
    ("", ["notes"]),  # pleine largeur, sans titre de section
]


class EquipmentFieldsMixin:
    """Libellés et sections communs à la création et à la fiche d'un équipement."""

    def setup_renewal_fields(self, sellable: bool) -> None:
        if "ownership" in self.fields:
            self.fields["ownership"].choices = [
                ("", "Société (par défaut)"),
                *Equipment.Ownership.choices,
            ]
            self.fields["ownership"].help_text = "Personnel : hors renouvellement et hors budget."
        self.fields["x3_reference"].label = "Référence X3"
        self.fields["purchase_price"].widget.attrs.update({"step": "0.01", "min": "0"})
        if not sellable:
            self.fields.pop("for_sale", None)
        else:
            self.fields["for_sale"].help_text = "PC non rattaché : à sortir du parc et à vendre."
        instance = self.instance
        default = instance.default_service_date if instance.pk else None
        field = self.fields["renewal_from"]
        if default:
            source = "l'inscription Intune" if instance.intune_service_date else "la date d'achat"
            field.help_text = (
                f"Par défaut, {source} ({default:%d/%m/%Y}). Corrigez-la si l'appareil est plus "
                "ancien (ré-enrôlement) ; videz-la pour revenir à cette date."
            )
            if not instance.renewal_from:
                self.initial["renewal_from"] = default
        else:
            field.help_text = "Sert au calcul du renouvellement (vide : date d'achat)."

    def clean_serial_number(self):
        """Un numéro de série n'est qu'une fois dans le parc : c'est par lui qu'Intune reprend
        un appareil saisi à la main (rapprochement)."""
        serial = normalize_serial(self.cleaned_data.get("serial_number"))
        if serial and not is_generic_serial(serial):
            other = Equipment.objects.filter(serial_number=serial).exclude(pk=self.instance.pk)
            if existing := other.select_related("type").first():
                raise forms.ValidationError(
                    f"Ce numéro de série est déjà dans le parc : {existing.type} « {existing} »."
                )
        return serial

    def clean_renewal_from(self):
        value = self.cleaned_data.get("renewal_from")
        default = self.instance.default_service_date if self.instance.pk else None
        return None if value == default else value  # identique à la date par défaut : rien

    def groups(self):
        result = []
        for title, names in FIELD_GROUPS:
            fields = [self[name] for name in names if name in self.fields]
            if fields:
                result.append({"title": title, "fields": fields, "wide": names == ["notes"]})
        return result


class EquipmentCreateForm(EquipmentFieldsMixin, forms.ModelForm):
    assigned_to = forms.ModelChoiceField(
        label="Affecté à",
        required=False,
        widget=forms.HiddenInput,
        queryset=DirectoryUser.objects.filter(is_active=True),
    )

    class Meta:
        model = Equipment
        # Ni IMEI, ni propriété, ni fin de garantie à la création : ils se complètent sur la
        # fiche (l'IMEI vient d'Intune pour un téléphone).
        fields = [
            "type",
            "x3_reference",
            "site",
            "status",
            "manufacturer",
            "model",
            "serial_number",
            "teamviewer_id",
            "purchase_date",
            "renewal_from",
            "purchase_price",
            "notes",
            "assigned_to",
        ]
        field_classes = {"teamviewer_id": TeamViewerIdField}
        widgets = {
            "purchase_date": DATE["widget"],
            "warranty_end": DATE["widget"],
            "renewal_from": DATE["widget"],
            "notes": forms.Textarea(attrs={"rows": 3}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["type"].queryset = EquipmentType.objects.filter(is_active=True)
        self.fields["site"].queryset = active_sites()
        self.setup_renewal_fields(sellable=False)
        self.fields["x3_reference"].required = True


class EquipmentEditForm(EquipmentFieldsMixin, forms.ModelForm):
    """Champs ITSM ; champs descriptifs seulement pour une saisie manuelle (FR-062)."""

    class Meta:
        model = Equipment
        fields = [
            "type",
            "x3_reference",
            "manufacturer",
            "model",
            "serial_number",
            "site",
            "status",
            "teamviewer_id",
            "purchase_date",
            "warranty_end",
            *RENEWAL_FIELDS,
            "notes",
        ]
        field_classes = {"teamviewer_id": TeamViewerIdField}
        widgets = {
            "purchase_date": DATE["widget"],
            "warranty_end": DATE["widget"],
            "renewal_from": DATE["widget"],
            "notes": forms.Textarea(attrs={"rows": 3}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        from inventory.services.renewal import can_be_sold

        self.fields["site"].queryset = active_sites()
        self.setup_renewal_fields(sellable=can_be_sold(self.instance))
        if self.instance.is_from_intune:
            for name in ("type", "manufacturer", "model", "serial_number"):
                del self.fields[name]


class EquipmentAssignForm(forms.Form):
    assigned_to = forms.ModelChoiceField(
        label="Affecter à",
        required=False,
        widget=forms.HiddenInput,
        queryset=DirectoryUser.objects.filter(is_active=True),
    )
    back_to_stock = forms.BooleanField(
        label="Repasser en stock si l'affectation est retirée", required=False, initial=True
    )


def _equipment_detail(item: Equipment) -> str:
    return " · ".join(filter(None, [str(item.type), item.serial_number]))


class SearchSelectMultiple(forms.SelectMultiple):
    """Choix multiple que le navigateur remplace par des étiquettes et un champ de recherche
    (app.js, `multiPick`, FR-064c). Chaque option porte un texte secondaire (`data-detail`,
    ex. l'e-mail) affiché dans les suggestions et pris en compte par la recherche. Sans
    JavaScript, la liste d'origine reste utilisable."""

    def __init__(self, detail=None, placeholder="Rechercher…", attrs=None):
        attrs = {"size": 8, "data-multi-pick": "", "data-placeholder": placeholder, **(attrs or {})}
        super().__init__(attrs)
        self.detail = detail

    def create_option(self, name, value, label, selected, index, subindex=None, attrs=None):
        option = super().create_option(name, value, label, selected, index, subindex, attrs)
        instance = getattr(value, "instance", None)
        if self.detail and instance is not None:
            option["attrs"]["data-detail"] = self.detail(instance)
        return option


class LicenceForm(forms.ModelForm):
    """Les personnes ne sont pas dans ce formulaire : elles se gèrent dans le tableau de la
    page (FR-064c, vue `licence_people`)."""

    class Meta:
        model = Licence
        fields = [
            "name",
            "vendor",
            "seats",
            "expires_at",
            "subsidiary",
            "assigned_equipment",
            "notes",
        ]
        widgets = {
            "expires_at": DATE["widget"],
            "notes": forms.Textarea(attrs={"rows": 3}),
            "assigned_equipment": SearchSelectMultiple(
                _equipment_detail, "Nom ou numéro de série…"
            ),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["assigned_equipment"].queryset = Equipment.objects.select_related("type")
        self.fields["subsidiary"].empty_label = "—"
        self.fields["assigned_equipment"].required = False
        if self.instance.is_microsoft:  # FR-064a : les postes suivent le tenant
            for name in ("vendor", "seats"):
                self.fields[name].disabled = True
            self.fields["seats"].help_text = "Synchronisé depuis Microsoft 365 (postes achetés)."


class EquipmentPlanForm(forms.ModelForm):
    """Équipement prévu d'une personne (FR-066), depuis sa fiche."""

    class Meta:
        model = PersonEquipmentPlan
        fields = ["pc_profile", "phone_need", "phone_type", "notes", "excluded"]
        widgets = {"notes": forms.Textarea(attrs={"rows": 2})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        default = PcProfile.default()
        self.fields["pc_profile"].queryset = PcProfile.objects.filter(is_active=True)
        self.fields["pc_profile"].empty_label = f"Par défaut ({default})" if default else "—"
        self.fields["phone_type"].queryset = PhoneType.objects.filter(is_active=True)
        self.fields["phone_type"].empty_label = "Selon l'appareil"


PRIORITY_CHOICES = [
    ("", "Toutes"),
    ("1", "1 - Urgent"),
    ("2", "2 - Année prochaine"),
    ("3", "3 - À compléter"),
    ("4", "4 - OK"),
]


class RenewalFilterForm(forms.Form):
    """Filtres de la page Renouvellement (FR-066c)."""

    q = forms.CharField(
        label="Recherche",
        required=False,
        widget=forms.TextInput(attrs={"type": "search", "placeholder": "Nom, e-mail…"}),
    )
    country = forms.ChoiceField(label="Pays", required=False)
    subsidiary = forms.ModelChoiceField(
        label="Entité", required=False, queryset=Subsidiary.objects.none(), empty_label="Toutes"
    )
    site = forms.ModelChoiceField(
        label="Site", required=False, queryset=Site.objects.none(), empty_label="Tous"
    )
    profile = forms.ModelChoiceField(
        label="Profil PC", required=False, queryset=PcProfile.objects.none(), empty_label="Tous"
    )
    priority = forms.ChoiceField(label="Priorité", required=False, choices=PRIORITY_CHOICES)
    pc_priority = forms.ChoiceField(
        label="Priorité PC",
        required=False,
        choices=[*PRIORITY_CHOICES, ("aucun", "Pas de PC prévu")],
    )
    tri = forms.CharField(required=False, widget=forms.HiddenInput)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        countries = (
            Subsidiary.objects.exclude(country="")
            .order_by("country")
            .values_list("country", flat=True)
            .distinct()
        )
        self.fields["country"].choices = [("", "Tous")] + [(c, c) for c in countries]
        self.fields["subsidiary"].queryset = Subsidiary.objects.filter(is_active=True)
        self.fields["site"].queryset = Site.objects.filter(is_active=True)
        self.fields["profile"].queryset = PcProfile.objects.filter(is_active=True)
