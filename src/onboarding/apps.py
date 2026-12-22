from django.apps import AppConfig


class OnboardingConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "onboarding"
    verbose_name = "Arrivées et départs"

    def ready(self):
        from core.dashboard import register_section

        from .dashboard import onboarding_dashboard

        register_section(
            "arrivees",
            "Arrivées et départs",
            "onboarding/dashboard.html",
            onboarding_dashboard,
            15,
        )
