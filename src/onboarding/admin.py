from django.contrib import admin

from .models import Movement, Step, StepTemplate


@admin.register(StepTemplate)
class StepTemplateAdmin(admin.ModelAdmin):
    """Modèle des checklists d'arrivée et de départ (FR-093) ; désactiver plutôt que supprimer
    garde l'historique des dossiers."""

    list_display = ["label", "kind", "condition", "delay_months", "order", "is_active"]
    list_editable = ["order", "is_active"]
    list_filter = ["kind", "is_active", "condition"]
    ordering = ["kind", "order", "pk"]


class StepInline(admin.TabularInline):
    model = Step
    extra = 0
    fields = ["label", "order", "available_on", "done_at", "done_by"]
    readonly_fields = ["done_at", "done_by"]


@admin.register(Movement)
class MovementAdmin(admin.ModelAdmin):
    list_display = ["__str__", "kind", "effective_date", "assignee", "completed_at", "cancelled_at"]
    list_filter = ["kind"]
    search_fields = ["given_name", "surname", "employee__display_name"]
    autocomplete_fields = []
    raw_id_fields = ["manager", "employee", "assignee", "created_by"]
    inlines = [StepInline]
