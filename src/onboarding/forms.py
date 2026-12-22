"""Formulaires des RH : déclaration d'une arrivée ou d'un départ (FR-091, FR-092)."""

from django import forms
from django.db.models import F

from directory.models import DirectoryUser, Site, Subsidiary
from inventory.models import Licence

from .models import Movement

DATE = forms.DateInput(format="%Y-%m-%d", attrs={"type": "date"})
YES_NO = [("oui", "Oui"), ("non", "Non")]
REQUIRED = "Ce champ est obligatoire."


class YesNoField(forms.TypedChoiceField):
    """Oui / Non obligatoire, sans valeur par défaut : la question doit être tranchée."""

    widget = forms.RadioSelect

    def __init__(self, **kwargs):
        super().__init__(
            choices=YES_NO,
            coerce=lambda value: value == "oui",
            empty_value=None,
            error_messages={"required": "Répondez par oui ou par non."},
            **kwargs,
        )

    def prepare_value(self, value):
        if value is True:
            return "oui"
        if value is False:
            return "non"
        return value


class PersonField(forms.ModelChoiceField):
    """Personne de l'annuaire choisie par le sélecteur (champ caché)."""

    widget = forms.HiddenInput

    def __init__(self, **kwargs):
        super().__init__(
            queryset=DirectoryUser.objects.filter(is_active=True),
            error_messages={
                "required": kwargs.pop("required_message", REQUIRED),
                "invalid_choice": "Personne introuvable dans l'annuaire.",
            },
            **kwargs,
        )


def licence_choices(movement: Movement | None = None):
    """Licences proposées à l'arrivée : celles du parc, sans les licences Microsoft qui n'ont
    pas de nom lisible (« Microsoft_Teams_Exploratory_Dept », essais et offres internes du
    tenant). Une licence déjà choisie sur le dossier reste proposée."""
    raw = Licence.objects.filter(microsoft_sku_id__isnull=False, name=F("microsoft_part_number"))
    keep = (
        movement.licences.all() if movement is not None and movement.pk else Licence.objects.none()
    )
    return Licence.objects.exclude(pk__in=raw.exclude(pk__in=keep)).order_by("name")


class ArrivalForm(forms.ModelForm):
    needs_laptop = YesNoField(label="Besoin d'un PC portable")
    needs_screen = YesNoField(label="Besoin d'un écran en plus")
    needs_phone = YesNoField(label="Besoin d'un téléphone portable")
    manager = PersonField(label="N+1", required_message="Choisissez le N+1 dans l'annuaire.")
    licences = forms.ModelMultipleChoiceField(
        label="Licences",
        queryset=Licence.objects.none(),
        required=False,
        widget=forms.CheckboxSelectMultiple,
    )

    class Meta:
        model = Movement
        fields = [
            "given_name",
            "surname",
            "job_title",
            "department",
            "subsidiary",
            "manager",
            "site",
            "needs_laptop",
            "needs_screen",
            "needs_phone",
            "effective_date",
            "personal_phone",
            "personal_email",
            "licences",
            "chorus_id",
            "x3_id",
            "comments",
        ]
        labels = {
            "given_name": "Prénom",
            "surname": "Nom",
            "job_title": "Fonction",
            "department": "Département",
            "subsidiary": "Société",
            "site": "Rattaché au site de",
            "effective_date": "Date d'entrée en fonction",
            "personal_phone": "Téléphone personnel",
            "personal_email": "E-mail personnel",
            "chorus_id": "Identifiant de paie Chorus",
            "x3_id": "Identifiant X3",
            "comments": "Commentaires",
        }
        help_texts = {"effective_date": ""}
        widgets = {
            "effective_date": DATE,
            "comments": forms.Textarea(attrs={"rows": 4}),
            "department": forms.TextInput(attrs={"list": "departements"}),
            "personal_phone": forms.TextInput(attrs={"type": "tel", "autocomplete": "off"}),
        }

    REQUIRED_FIELDS = [
        "given_name",
        "surname",
        "job_title",
        "department",
        "subsidiary",
        "site",
        "effective_date",
    ]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["subsidiary"].queryset = Subsidiary.objects.filter(is_active=True)
        self.fields["site"].queryset = Site.objects.filter(is_active=True)
        self.fields["licences"].queryset = licence_choices(self.instance)
        for name in self.REQUIRED_FIELDS:
            self.fields[name].required = True
            self.fields[name].error_messages["required"] = REQUIRED
        self.fields["subsidiary"].empty_label = "Choisir la société"
        self.fields["site"].empty_label = "Choisir le site"
        self.fields["effective_date"].error_messages["invalid"] = "Date invalide."

    def save(self, commit=True):
        movement = super().save(commit=False)
        movement.kind = Movement.Kind.ARRIVEE
        if commit:
            movement.save()
            self.save_m2m()
        return movement


class DepartureForm(forms.ModelForm):
    employee = PersonField(
        label="Employé qui part", required_message="Choisissez l'employé dans l'annuaire."
    )

    class Meta:
        model = Movement
        fields = ["employee", "effective_date", "comments"]
        labels = {"effective_date": "Date de fin du contrat", "comments": "Commentaires"}
        help_texts = {"effective_date": ""}
        widgets = {"effective_date": DATE, "comments": forms.Textarea(attrs={"rows": 4})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["effective_date"].error_messages.update(
            {"required": REQUIRED, "invalid": "Date invalide."}
        )

    def clean_employee(self):
        employee = self.cleaned_data["employee"]
        others = Movement.objects.filter(
            kind=Movement.Kind.DEPART, employee=employee, completed_at=None, cancelled_at=None
        )
        if self.instance.pk:
            others = others.exclude(pk=self.instance.pk)
        if others.exists():
            raise forms.ValidationError(
                f"Un départ est déjà en cours pour {employee} ({others.first().reference})."
            )
        return employee

    def save(self, commit=True):
        movement = super().save(commit=False)
        movement.kind = Movement.Kind.DEPART
        if commit:
            movement.save()
            self.save_m2m()
        return movement


class StepForm(forms.Form):
    label = forms.CharField(
        label="Nouvelle étape",
        max_length=255,
        error_messages={"required": "Indiquez l'intitulé de l'étape."},
    )
