"""Formulaires du parc et des licences."""

from django import forms

from directory.models import DirectoryUser, Site, Subsidiary

from .models import Equipment, EquipmentType, Licence, PcProfile, PersonEquipmentPlan, PhoneType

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


# Renouvellement (FR-066a) : propriété, date retenue, prix d'achat, IMEI.
RENEWAL_FIELDS = ("ownership", "renewal_from", "purchase_price", "imei")


def _renewal_labels(form) -> None:
    form.fields["ownership"].choices = [
        ("", "Automatique (Intune, sinon société)"),
        *Equipment.Ownership.choices,
    ]


class EquipmentCreateForm(forms.ModelForm):
    assigned_to = forms.ModelChoiceField(
        label="Affecté à",
        required=False,
        widget=forms.HiddenInput,
        queryset=DirectoryUser.objects.filter(is_active=True),
    )

    class Meta:
        model = Equipment
        fields = [
            "type",
            "name",
            "site",
            "status",
            "manufacturer",
            "model",
            "serial_number",
            "teamviewer_id",
            "purchase_date",
            "warranty_end",
            *RENEWAL_FIELDS,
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
        _renewal_labels(self)


class EquipmentEditForm(forms.ModelForm):
    """Champs ITSM ; champs descriptifs seulement pour une saisie manuelle (FR-062)."""

    class Meta:
        model = Equipment
        fields = [
            "type",
            "name",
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
        self.fields["site"].queryset = active_sites()
        _renewal_labels(self)
        if self.instance.is_from_intune:
            for name in ("type", "name", "manufacturer", "model", "serial_number"):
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
