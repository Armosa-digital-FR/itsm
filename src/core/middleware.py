"""En-têtes de cache des pages applicatives."""


class NoStoreForAuthenticatedPages:
    """Pages HTML d'un utilisateur connecté : jamais conservées par le navigateur.

    Sans cela, le bouton « Précédent » réaffiche une copie de la page (cache d'historique) :
    une liste de tickets revient avec l'ancien technicien affecté tant qu'on ne la recharge
    pas. Évite aussi de laisser des données de tickets dans le cache d'un poste partagé.
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        user = getattr(request, "user", None)
        if (
            user is not None
            and user.is_authenticated
            and response.get("Content-Type", "").startswith("text/html")
            and not response.has_header("Cache-Control")
        ):
            response["Cache-Control"] = "no-store, private"
        return response
