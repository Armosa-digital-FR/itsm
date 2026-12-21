from django.urls import path

from . import views

app_name = "onboarding"

urlpatterns = [
    path("arrivees-departs/", views.movement_list, name="list"),
    path("arrivees-departs/arrivee/", views.arrival_new, name="arrival_new"),
    path("arrivees-departs/depart/", views.departure_new, name="departure_new"),
    path("arrivees-departs/<int:pk>/", views.movement_detail, name="detail"),
    path("arrivees-departs/<int:pk>/modifier/", views.movement_edit, name="edit"),
    path("arrivees-departs/<int:pk>/annuler/", views.movement_cancel, name="cancel"),
    path("arrivees-departs/<int:pk>/affecter/", views.movement_assign, name="assign"),
    path("arrivees-departs/<int:pk>/etapes/", views.step_add, name="step_add"),
    path(
        "arrivees-departs/<int:pk>/etapes/<int:step_pk>/",
        views.step_toggle,
        name="step_toggle",
    ),
    path(
        "arrivees-departs/<int:pk>/etapes/<int:step_pk>/supprimer/",
        views.step_delete,
        name="step_delete",
    ),
]
