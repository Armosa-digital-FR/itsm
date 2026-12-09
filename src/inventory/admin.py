from django.contrib import admin

from .models import Equipment, EquipmentType, Licence, PcProfile, PersonEquipmentPlan, PhoneType


@admin.register(EquipmentType)
class EquipmentTypeAdmin(admin.ModelAdmin):
    """Types extensibles (FR-060) ; désactiver plutôt que supprimer."""

    list_display = ["name", "is_active"]
    list_filter = ["is_active"]
    actions = ["deactivate"]

    def has_delete_permission(self, request, obj=None):
        return False

    @admin.action(description="Désactiver les types sélectionnés")
    def deactivate(self, request, queryset):
        self.message_user(request, f"{queryset.update(is_active=False)} type(s) désactivé(s).")


@admin.register(Equipment)
class EquipmentAdmin(admin.ModelAdmin):
    """Consultation et suppression (administrateurs, auditée) ; la saisie se fait dans le parc."""

    list_display = ["name", "type", "source", "site", "status", "assigned_to", "serial_number"]
    list_filter = ["source", "status", "type", "site"]
    search_fields = ["name", "serial_number"]
    list_select_related = ["type", "site", "assigned_to"]

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False


@admin.register(Licence)
class LicenceAdmin(admin.ModelAdmin):
    list_display = ["name", "vendor", "seats", "expires_at", "subsidiary"]
    search_fields = ["name", "vendor"]

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False


@admin.register(PcProfile)
class PcProfileAdmin(admin.ModelAdmin):
    """Profils PC et prix de référence du budget de renouvellement (FR-066)."""

    list_display = [
        "name",
        "reference_price",
        "renewal_cycle_years",
        "needs_pc",
        "is_default",
        "order",
        "is_active",
    ]
    list_editable = ["reference_price", "renewal_cycle_years", "order", "is_active"]

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(PhoneType)
class PhoneTypeAdmin(admin.ModelAdmin):
    list_display = [
        "name",
        "reference_price",
        "renewal_cycle_years",
        "manufacturers",
        "order",
        "is_active",
    ]
    list_editable = ["reference_price", "renewal_cycle_years", "order", "is_active"]

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(PersonEquipmentPlan)
class PersonEquipmentPlanAdmin(admin.ModelAdmin):
    """Consultation ; la saisie se fait depuis la fiche de la personne."""

    list_display = ["person", "pc_profile", "phone_need", "phone_type", "updated_at"]
    list_filter = ["pc_profile", "phone_need", "phone_type"]
    search_fields = ["person__display_name", "person__email"]
    list_select_related = ["person", "pc_profile", "phone_type"]

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False
