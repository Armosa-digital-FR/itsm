"""Navigation principale : n'affiche que les sections dont la route existe."""

from django.urls import NoReverseMatch, reverse

NAV = [
    ("Accueil", "core:home", "core", {"home"}),
    ("Tickets", "helpdesk:ticket_list", "helpdesk", {"ticket_list", "ticket_detail", "ticket_new"}),
    ("Suivi", "helpdesk:tracking", "helpdesk", {"tracking"}),
    ("Base de résolution", "helpdesk:knowledge", "helpdesk", {"knowledge"}),
    (
        "Parc",
        "inventory:renewal_list",
        "inventory",
        {
            "equipment_list",
            "equipment_detail",
            "equipment_new",
            "renewal_list",
            "renewal_summary",
            "renewal_unattached",
            "renewal_import",
        },
    ),
    (
        "Licences",
        "inventory:licence_list",
        "inventory",
        {"licence_list", "licence_detail", "licence_new"},
    ),
    ("Arrivées/départs", "onboarding:list", "onboarding", None),  # toutes ses pages
]
# Seules sections ouvertes aux RH (FR-090).
HR_SECTIONS = {"onboarding:list"}


def navigation(request):
    from django.conf import settings

    dev_mode = {"dev_mode": settings.DEBUG}
    user = getattr(request, "user", None)
    if not (user and user.is_authenticated and getattr(user, "can_use_onboarding", False)):
        return {"nav_items": [], **dev_mode}
    match = getattr(request, "resolver_match", None)
    items = []
    for label, name, namespace, url_names in NAV:
        if not user.is_technician and name not in HR_SECTIONS:
            continue
        try:
            url = reverse(name)
        except NoReverseMatch:
            continue
        active = bool(
            match
            and match.namespace == namespace
            and (url_names is None or match.url_name in url_names)
        )
        items.append({"label": label, "url": url, "active": active})
    if user.is_admin:
        items.append({"label": "Administration", "url": reverse("admin:index"), "active": False})
    return {"nav_items": items, **dev_mode}
