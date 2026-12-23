from django.urls import path

from . import views

app_name = "inventory"

urlpatterns = [
    path("inventory/", views.equipment_list, name="equipment_list"),
    path("inventory/renouvellement/", views.renewal_list, name="renewal_list"),
    path("inventory/renouvellement/export.csv", views.renewal_export, name="renewal_export"),
    path("inventory/renouvellement/synthese/", views.renewal_summary, name="renewal_summary"),
    path("inventory/renouvellement/import/", views.renewal_import, name="renewal_import"),
    path(
        "inventory/renouvellement/non-rattaches/",
        views.renewal_unattached,
        name="renewal_unattached",
    ),
    path(
        "inventory/personnes/<uuid:entra_id>/equipement-prevu/",
        views.equipment_plan,
        name="equipment_plan",
    ),
    path("inventory/export.csv", views.equipment_export, name="equipment_export"),
    path("inventory/new/", views.equipment_new, name="equipment_new"),
    path("inventory/person-equipment/", views.person_equipment_choices, name="person_equipment"),
    path("inventory/<int:pk>/", views.equipment_detail, name="equipment_detail"),
    path("inventory/<int:pk>/assign/", views.equipment_assign, name="equipment_assign"),
    path("inventory/<int:pk>/supprimer/", views.equipment_delete, name="equipment_delete"),
    path("inventory/<int:pk>/a-vendre/", views.equipment_for_sale, name="equipment_for_sale"),
    path("licences/", views.licence_list, name="licence_list"),
    path("licences/new/", views.licence_new, name="licence_new"),
    path("licences/<int:pk>/", views.licence_detail, name="licence_detail"),
    path("licences/<int:pk>/personnes/", views.licence_people, name="licence_people"),
    path("licences/new/personnes/", views.licence_people, name="licence_people_draft"),
    path(
        "licences/personnes/recherche/",
        views.licence_people_search,
        name="licence_people_search",
    ),
]
