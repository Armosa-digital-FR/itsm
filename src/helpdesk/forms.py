"""Formulaires des tickets."""

import re

from django import forms
from django.core.validators import validate_email
from django.utils import timezone

from directory.models import Account, DirectoryUser, Site, Subsidiary
from inventory.models import Equipment

from .models import Category, TechnicianGroup, Ticket, TicketNote, Tool
from .services import catalog


class MultipleFileInput(forms.ClearableFileInput):
    allow_multiple_selected = True


class MultipleFileField(forms.FileField):
    def __init__(self, *args, **kwargs):
        kwargs.setdefault("widget", MultipleFileInput())
        kwargs.setdefault("required", False)
        super().__init__(*args, **kwargs)

    def clean(self, data, initial=None):
        if not data:
            return []
        items = data if isinstance(data, list | tuple) else [data]
        return [super(MultipleFileField, self).clean(item, initial) for item in items]


CC_LIMIT = 10


class EmailListField(forms.Field):
    """Adresses en copie (FR-014h) : une par champ caché, ou séparées par , ; ou espace."""

    widget = forms.MultipleHiddenInput

    def __init__(self, *args, **kwargs):
        kwargs.setdefault("required", False)
        super().__init__(*args, **kwargs)

    def to_python(self, value):
        values = value if isinstance(value, list | tuple) else [value or ""]
        emails, seen = [], set()
        for raw in values:
            for item in re.split(r"[\s,;]+", str(raw)):
                item = item.strip().strip("<>")
                if item and item.lower() not in seen:
                    seen.add(item.lower())
                    emails.append(item.lower())
        return emails

    def validate(self, value):
        super().validate(value)
        invalid = []
        for email in value:
            try:
                validate_email(email)
            except forms.ValidationError:
                invalid.append(email)
        if invalid:
            raise forms.ValidationError(f"Adresse e-mail invalide : {', '.join(invalid)}.")
        if len(value) > CC_LIMIT:
            raise forms.ValidationError(f"{CC_LIMIT} personnes en copie au maximum.")


class CatalogSelect(forms.Select):
    """Liste déroulante dont chaque option porte des attributs `data-*` (FR-017a) : parente
    d'une catégorie, catégorie d'un outil. Le filtrage côté navigateur s'en sert."""

    def __init__(self, attrs=None, choices=()):
        super().__init__(attrs, choices)
        self.option_data = {}

    def __deepcopy__(self, memo):
        copy = super().__deepcopy__(memo)
        copy.option_data = dict(self.option_data)
        return copy

    def create_option(self, name, value, label, selected, index, subindex=None, attrs=None):
        option = super().create_option(name, value, label, selected, index, subindex, attrs)
        option["attrs"].update(self.option_data.get(str(value), {}))
        return option


class CategoryChoiceField(forms.ModelChoiceField):
    """Catégories actives, libellées par leur chemin complet et triées par ce chemin."""

    widget = CatalogSelect

    def __init__(self, **kwargs):
        queryset = Category.objects.filter(is_active=True).select_related("parent__parent")
        super().__init__(queryset=queryset, **kwargs)

    def refresh_choices(self):
        """Calculé à l'instanciation du formulaire (jamais à l'import du module)."""
        categories = list(self.queryset)
        self.choices = [("", "—")] + sorted(
            ((c.pk, c.full_path) for c in categories), key=lambda item: item[1].lower()
        )
        self.widget.attrs["data-catalog"] = "category"
        self.widget.option_data = {
            str(c.pk): {"data-parent": c.parent_id} for c in categories if c.parent_id
        }


class ToolChoiceField(forms.ModelChoiceField):
    """Outils actifs ; chaque option indique la catégorie de l'outil (FR-017a)."""

    widget = CatalogSelect

    def __init__(self, **kwargs):
        kwargs.setdefault("queryset", Tool.objects.filter(is_active=True))
        kwargs.setdefault("empty_label", "—")
        super().__init__(**kwargs)

    def refresh_choices(self):
        self.widget.attrs["data-catalog"] = "tool"
        self.widget.option_data = {
            str(t.pk): {"data-category": t.category_id}
            for t in self.queryset.select_related("category")
            if catalog.tool_domain(t)
        }


class ITSMForm(forms.Form):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            if isinstance(field, CategoryChoiceField | ToolChoiceField):
                field.refresh_choices()


class CatalogCheckMixin:
    """Saisie liée catégorie / outil (FR-017a) : choisir un outil complète la catégorie dans le
    navigateur ; le serveur refuse un outil rattaché à une autre branche que la catégorie."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["tool"].widget.attrs["data-catalog-fill"] = ""

    def clean(self):
        data = super().clean()
        category, tool = data.get("category"), data.get("tool")
        if not catalog.tool_fits(category, tool):
            self.add_error("tool", catalog.mismatch_message(category, tool))
        return data


def technicians():
    return (
        Account.objects.filter(is_active=True)
        .exclude(roles=[])
        .select_related("directory_user")
        .order_by("directory_user__display_name", "username")
    )


class TechnicianChoiceField(forms.ModelChoiceField):
    def label_from_instance(self, obj):
        return obj.display_name


class TicketFilterForm(ITSMForm):
    TAB_CHOICES = [
        ("a_traiter", "À traiter"),
        ("en_cours", "En cours"),
        ("traites", "Traités"),
        ("tous", "Tous"),
    ]

    q = forms.CharField(
        label="Recherche",
        required=False,
        widget=forms.TextInput(attrs={"type": "search", "placeholder": "Titre, n°, demandeur…"}),
    )
    onglet = forms.ChoiceField(choices=TAB_CHOICES, required=False, widget=forms.HiddenInput)
    tri = forms.CharField(required=False, widget=forms.HiddenInput)  # FR-085
    priority = forms.ChoiceField(
        label="Priorité", required=False, choices=[("", "Toutes"), *Ticket.Priority.choices]
    )
    assignee = forms.ChoiceField(label="Assigné", required=False)
    group = forms.ModelChoiceField(
        label="Groupe", required=False, queryset=TechnicianGroup.objects.all(), empty_label="Tous"
    )
    subsidiary = forms.ModelChoiceField(
        label="Entité",
        required=False,
        queryset=Subsidiary.objects.filter(is_active=True),
        empty_label="Toutes",
    )
    site = forms.ModelChoiceField(
        label="Site",
        required=False,
        queryset=Site.objects.filter(is_active=True),
        empty_label="Tous",
    )
    category = CategoryChoiceField(label="Catégorie", required=False)
    tool = ToolChoiceField(label="Outil", required=False, empty_label="Tous")
    breached = forms.BooleanField(label="Délai dépassé", required=False)
    mon_temps = forms.BooleanField(label="J'y ai passé du temps", required=False)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["assignee"].choices = [
            ("", "Tous"),
            ("moi", "Moi"),
            ("mes_groupes", "Mes groupes (à prendre)"),
            ("aucun", "Non affecté (dispatch)"),
            *[(str(a.pk), a.display_name) for a in technicians()],
        ]


class TicketCreateForm(CatalogCheckMixin, ITSMForm):
    requester = forms.ModelChoiceField(
        label="Demandeur",
        queryset=DirectoryUser.objects.filter(is_active=True),
        widget=forms.HiddenInput,
        error_messages={"required": "Choisissez le demandeur dans l'annuaire."},
    )
    title = forms.CharField(label="Titre", max_length=255)
    description = forms.CharField(label="Description", required=False, widget=forms.Textarea)
    # HTML de l'éditeur enrichi (images intégrées, FR-014c) ; vide sans JavaScript.
    description_html = forms.CharField(required=False, widget=forms.HiddenInput)
    type = forms.ChoiceField(
        label="Type", required=False, choices=[("", "—"), *Ticket.Type.choices]
    )
    category = CategoryChoiceField(label="Catégorie", required=False)
    tool = ToolChoiceField(label="Outil", required=False)
    priority = forms.ChoiceField(
        label="Priorité", choices=Ticket.Priority.choices, initial=Ticket.Priority.NORMALE
    )
    files = MultipleFileField(label="Pièces jointes")
    equipment = forms.ModelMultipleChoiceField(
        label="Équipements",
        required=False,
        widget=forms.MultipleHiddenInput,
        queryset=Equipment.objects.all(),
    )


class QualifyForm(CatalogCheckMixin, ITSMForm):
    type = forms.ChoiceField(
        label="Type", required=False, choices=[("", "—"), *Ticket.Type.choices]
    )
    category = CategoryChoiceField(label="Catégorie", required=False)
    tool = ToolChoiceField(label="Outil", required=False)
    priority = forms.ChoiceField(label="Priorité", choices=Ticket.Priority.choices)
    subsidiary = forms.ModelChoiceField(
        label="Entité",
        required=False,
        queryset=Subsidiary.objects.filter(is_active=True),
        empty_label="—",
    )
    site = forms.ModelChoiceField(
        label="Site",
        required=False,
        queryset=Site.objects.filter(is_active=True),
        empty_label="—",
    )
    requester = forms.ModelChoiceField(
        label="Demandeur",
        required=False,
        widget=forms.HiddenInput,
        queryset=DirectoryUser.objects.filter(is_active=True),
    )


class RequesterForm(forms.Form):
    """Changement de demandeur (FR-014i)."""

    requester = forms.ModelChoiceField(
        label="Nouveau demandeur",
        widget=forms.HiddenInput,
        queryset=DirectoryUser.objects.filter(is_active=True),
        error_messages={"required": "Choisissez le nouveau demandeur."},
    )
    acknowledge = forms.BooleanField(
        label="Lui envoyer l'accusé de réception", required=False, initial=True
    )


class CatalogSelectForm(CatalogCheckMixin, ITSMForm):
    """Listes Catégorie et Outil seules, réaffichées après une création rapide."""

    category = CategoryChoiceField(label="Catégorie", required=False)
    tool = ToolChoiceField(label="Outil", required=False)


class CategoryQuickForm(forms.Form):
    """Nouvelle catégorie saisie sous la liste déroulante (FR-019a). Pas d'attribut `required` :
    ces champs sont imbriqués dans le formulaire de qualification et ne doivent pas le bloquer."""

    use_required_attribute = False

    new_category_name = forms.CharField(label="Nom de la catégorie", max_length=255)
    new_category_parent = forms.ModelChoiceField(
        label="Rattachée à",
        required=False,
        queryset=Category.objects.filter(is_active=True, level__lt=3),
        empty_label="— (catégorie principale)",
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        field = self.fields["new_category_parent"]
        field.choices = [("", field.empty_label)] + sorted(
            ((c.pk, c.full_path) for c in field.queryset.select_related("parent")),
            key=lambda item: item[1].lower(),
        )


class ToolQuickForm(forms.Form):
    """Nouvel outil saisi sous la liste déroulante (FR-019a)."""

    use_required_attribute = False

    new_tool_name = forms.CharField(label="Nom de l'outil", max_length=255)
    new_tool_group = forms.ModelChoiceField(
        label="Groupe compétent",
        required=False,
        queryset=TechnicianGroup.objects.all(),
        empty_label="— (aucun)",
    )
    new_tool_category = CategoryChoiceField(label="Catégorie de l'outil", required=False)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        field = self.fields["new_tool_category"]
        field.refresh_choices()
        field.widget.attrs.pop("data-catalog")
        field.widget.attrs["data-tool-category"] = ""  # préremplie avec la catégorie du ticket


class StatusForm(forms.Form):
    status = forms.ChoiceField(choices=Ticket.Status.choices)
    resolution = forms.CharField(
        label="Résolution", required=False, widget=forms.Textarea(attrs={"rows": 4})
    )
    resolution_html = forms.CharField(required=False, widget=forms.HiddenInput)


class AssignForm(forms.Form):
    assignee = TechnicianChoiceField(
        label="Technicien", required=False, queryset=technicians(), empty_label="—"
    )
    group = forms.ModelChoiceField(
        label="Groupe", required=False, queryset=TechnicianGroup.objects.all(), empty_label="—"
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["assignee"].queryset = technicians()

    def clean(self):
        data = super().clean()
        if not data.get("assignee") and not data.get("group"):
            raise forms.ValidationError("Choisissez un technicien ou un groupe.")
        return data


class BulkAssignForm(AssignForm):
    from_technician = TechnicianChoiceField(label="Tickets de", queryset=technicians())

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["from_technician"].queryset = Account.objects.exclude(roles=[]).select_related(
            "directory_user"
        )


class NoteForm(forms.Form):
    visibility = forms.ChoiceField(
        label="Visibilité",
        choices=TicketNote.Visibility.choices,
        initial=TicketNote.Visibility.INTERNE,
        widget=forms.RadioSelect,
    )
    body = forms.CharField(
        label="Message", required=False, widget=forms.Textarea(attrs={"rows": 5})
    )
    body_html = forms.CharField(required=False, widget=forms.HiddenInput)
    cc = EmailListField(label="Copie (Cc)")
    files = MultipleFileField(label="Pièces jointes")

    def clean(self):
        data = super().clean()
        has_image = "<img" in (data.get("body_html") or "").lower()
        if not (data.get("body") or "").strip() and not has_image:
            raise forms.ValidationError("La note est vide.")
        return data


class TimeForm(forms.Form):
    # Format ISO imposé : un <input type="date"> ignore une valeur « 21/10/2026 ».
    date = forms.DateField(
        label="Date", widget=forms.DateInput(format="%Y-%m-%d", attrs={"type": "date"})
    )
    minutes = forms.IntegerField(label="Durée (minutes)", min_value=1, max_value=1440)
    comment = forms.CharField(label="Commentaire", required=False, max_length=500)

    def __init__(self, *args, **kwargs):
        kwargs.setdefault("initial", {"date": timezone.localdate()})
        super().__init__(*args, **kwargs)

    def clean_date(self):
        value = self.cleaned_data["date"]
        if value > timezone.localdate():
            raise forms.ValidationError("La date ne peut pas être dans le futur.")
        return value


class EquipmentLinkForm(forms.Form):
    equipment = forms.ModelChoiceField(queryset=Equipment.objects.all())
    action = forms.ChoiceField(choices=[("lier", "Lier"), ("delier", "Délier")])


class KnowledgeSearchForm(ITSMForm):
    q = forms.CharField(
        label="Recherche",
        required=False,
        widget=forms.TextInput(
            attrs={"type": "search", "placeholder": "Ex. : imprimante bourrage, VPN certificat…"}
        ),
    )
    category = CategoryChoiceField(label="Catégorie", required=False)
    tool = ToolChoiceField(
        label="Outil", required=False, empty_label="Tous", queryset=Tool.objects.all()
    )
    subsidiary = forms.ModelChoiceField(
        label="Entité", required=False, empty_label="Toutes", queryset=Subsidiary.objects.all()
    )
    date_from = forms.DateField(
        label="Fermé depuis le",
        required=False,
        widget=forms.DateInput(format="%Y-%m-%d", attrs={"type": "date"}),
    )
    date_to = forms.DateField(
        label="Jusqu'au",
        required=False,
        widget=forms.DateInput(format="%Y-%m-%d", attrs={"type": "date"}),
    )


DATETIME = forms.DateTimeInput(format="%Y-%m-%dT%H:%M", attrs={"type": "datetime-local"})


class DeadlineForm(forms.Form):
    """Échéance de prise en compte saisie sur le ticket (FR-037a)."""

    ack_due_at = forms.DateTimeField(
        label="Nouvelle échéance",
        widget=DATETIME,
        input_formats=["%Y-%m-%dT%H:%M"],
        error_messages={
            "required": "Indiquez la nouvelle échéance.",
            "invalid": "Date et heure invalides.",
        },
    )


class RemoteSessionForm(forms.Form):
    """Déclaration d'une intervention TeamViewer réalisée (US7)."""

    equipment = forms.ModelChoiceField(label="Appareil", queryset=Equipment.objects.none())
    started_at = forms.DateTimeField(
        label="Début", widget=DATETIME, input_formats=["%Y-%m-%dT%H:%M"]
    )
    ended_at = forms.DateTimeField(label="Fin", widget=DATETIME, input_formats=["%Y-%m-%dT%H:%M"])
    comment = forms.CharField(label="Commentaire", required=False, max_length=500)

    def __init__(self, *args, ticket=None, **kwargs):
        super().__init__(*args, **kwargs)
        if ticket is not None:
            from django.db.models import Q

            criteria = Q(tickets=ticket)
            if ticket.requester_id:
                criteria |= Q(assigned_to=ticket.requester)
            self.fields["equipment"].queryset = (
                Equipment.objects.filter(criteria).select_related("type").distinct()
            )
        self.fields["equipment"].label_from_instance = lambda e: (
            f"{e.type} · {e.name}" + (f" (TeamViewer {e.teamviewer_id})" if e.teamviewer_id else "")
        )


class TimeEntryEditForm(TimeForm):
    """Correction d'une saisie de temps par son auteur (FR-035a)."""
