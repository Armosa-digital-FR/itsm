"""Pastilles de l'en-tête : « Mentions » (FR-014d) et « Notifications » (FR-084a)."""


def mentions(request):
    user = getattr(request, "user", None)
    if not (user and user.is_authenticated and getattr(user, "is_technician", False)):
        return {}
    from helpdesk.services import notifications
    from helpdesk.services.mentions import unread_count

    return {
        "mentions_unread": unread_count(user),
        "notifications_unread": notifications.unread_count(user),
    }
