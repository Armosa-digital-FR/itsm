from django.urls import path

from . import views

app_name = "helpdesk"

urlpatterns = [
    path("tickets/", views.ticket_list, name="ticket_list"),
    path("demande/cloturer/<str:token>/", views.requester_close, name="requester_close"),
    path("tickets/alertes/", views.ticket_alerts, name="ticket_alerts"),
    path("notifications/", views.notification_panel, name="notifications"),
    path("notifications/lues/", views.notifications_seen, name="notifications_seen"),
    path("tickets/export.csv", views.ticket_export, name="ticket_export"),
    path("tickets/new/", views.ticket_new, name="ticket_new"),
    path("tickets/bulk-assign/", views.bulk_assign, name="bulk_assign"),
    path("tickets/<int:number>/", views.ticket_detail, name="ticket_detail"),
    path("tickets/<int:number>/qualify/", views.ticket_qualify, name="ticket_qualify"),
    path("tickets/<int:number>/status/", views.ticket_status, name="ticket_status"),
    path("tickets/<int:number>/take/", views.ticket_take, name="ticket_take"),
    path("tickets/<int:number>/supprimer/", views.ticket_delete, name="ticket_delete"),
    path("tickets/<int:number>/demandeur/", views.ticket_requester, name="ticket_requester"),
    path("tickets/<int:number>/echeance/", views.ticket_deadline, name="ticket_deadline"),
    path("tickets/<int:number>/assign/", views.ticket_assign, name="ticket_assign"),
    path("tickets/<int:number>/notes/", views.ticket_note, name="ticket_note"),
    path("tickets/<int:number>/time/", views.ticket_time, name="ticket_time"),
    path("time-entries/<int:pk>/", views.time_entry_edit, name="time_entry_edit"),
    path("time-entries/<int:pk>/delete/", views.time_entry_delete, name="time_entry_delete"),
    path("tickets/<int:number>/equipment/", views.ticket_equipment, name="ticket_equipment"),
    path("tickets/<int:number>/remote/", views.ticket_remote, name="ticket_remote"),
    path("quick-create/<str:kind>/", views.quick_create, name="quick_create"),
    path("mentions/", views.mention_list, name="mentions"),
    path("tracking/", views.tracking, name="tracking"),
    path("knowledge/", views.knowledge_search, name="knowledge"),
    path("tickets/<int:number>/suggestions/", views.ticket_suggestions, name="ticket_suggestions"),
    path("attachments/<int:pk>/", views.attachment_download, name="attachment"),
    path("editeur/image-distante/", views.remote_image, name="remote_image"),
]
