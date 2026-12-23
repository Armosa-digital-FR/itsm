"""Fabriques de données de test (factory_boy)."""

import uuid

import factory

from directory.models import Account, DirectoryUser, Site, Subsidiary


class SubsidiaryFactory(factory.django.DjangoModelFactory):
    class Meta:
        model = Subsidiary
        django_get_or_create = ("name",)

    name = factory.Sequence(lambda n: f"Filiale {n}")


class SiteFactory(factory.django.DjangoModelFactory):
    class Meta:
        model = Site
        django_get_or_create = ("name",)

    name = factory.Sequence(lambda n: f"Site {n}")
    subsidiary = factory.SubFactory(SubsidiaryFactory)


class DirectoryUserFactory(factory.django.DjangoModelFactory):
    class Meta:
        model = DirectoryUser

    entra_id = factory.LazyFunction(uuid.uuid4)
    given_name = factory.Sequence(lambda n: f"Prénom{n}")
    surname = factory.Sequence(lambda n: f"Nom{n}")
    display_name = factory.LazyAttribute(lambda o: f"{o.given_name} {o.surname}")
    email = factory.LazyAttribute(lambda o: f"{o.given_name}.{o.surname}@armosa.test".lower())
    upn = factory.LazyAttribute(lambda o: o.email)
    subsidiary = factory.SubFactory(SubsidiaryFactory)
    site = factory.SubFactory(SiteFactory)
    department = "Comptabilité"
    job_title = "Comptable"


class AccountFactory(factory.django.DjangoModelFactory):
    class Meta:
        model = Account

    directory_user = factory.SubFactory(DirectoryUserFactory)
    username = factory.LazyAttribute(lambda o: str(o.directory_user.entra_id))
    roles = factory.LazyFunction(lambda: [Account.ROLE_TECHNICIAN])

    class Params:
        admin = factory.Trait(roles=[Account.ROLE_ADMIN, Account.ROLE_TECHNICIAN])
        no_role = factory.Trait(roles=[])
        hr = factory.Trait(roles=[Account.ROLE_HR])


# --- Tickets ---------------------------------------------------------------

from helpdesk.models import Category, TechnicianGroup, Ticket, Tool  # noqa: E402


class CategoryFactory(factory.django.DjangoModelFactory):
    class Meta:
        model = Category

    name = factory.Sequence(lambda n: f"Catégorie {n}")


class TechnicianGroupFactory(factory.django.DjangoModelFactory):
    class Meta:
        model = TechnicianGroup

    name = factory.Sequence(lambda n: f"Groupe {n}")


class ToolFactory(factory.django.DjangoModelFactory):
    class Meta:
        model = Tool

    name = factory.Sequence(lambda n: f"Outil {n}")


class TicketFactory(factory.django.DjangoModelFactory):
    class Meta:
        model = Ticket

    title = factory.Sequence(lambda n: f"Demande {n}")
    description = "L'écran reste noir."
    channel = Ticket.Channel.EMAIL
    mailbox = "support@armosa.test"
    requester = factory.SubFactory(DirectoryUserFactory)
    requester_email = factory.LazyAttribute(lambda o: o.requester.email if o.requester else "")
    subsidiary = factory.LazyAttribute(lambda o: o.requester.subsidiary if o.requester else None)

    class Params:
        qualified = factory.Trait(
            type=Ticket.Type.INCIDENT, category=factory.SubFactory(CategoryFactory)
        )


# --- Parc ------------------------------------------------------------------------

from inventory.models import Equipment, EquipmentType, Licence  # noqa: E402


class EquipmentFactory(factory.django.DjangoModelFactory):
    class Meta:
        model = Equipment

    type = factory.LazyFunction(lambda: EquipmentType.objects.get_or_create(name="Écran")[0])
    name = factory.Sequence(lambda n: f"Équipement {n}")
    site = factory.SubFactory(SiteFactory)
    serial_number = factory.Sequence(lambda n: f"SN{n:06d}")


class LicenceFactory(factory.django.DjangoModelFactory):
    class Meta:
        model = Licence

    name = factory.Sequence(lambda n: f"Licence {n}")
    seats = 5


# --- Arrivées et départs ------------------------------------------------------------

import datetime  # noqa: E402

from onboarding.models import Movement  # noqa: E402


class ArrivalFactory(factory.django.DjangoModelFactory):
    class Meta:
        model = Movement

    kind = Movement.Kind.ARRIVEE
    given_name = "Léon"
    surname = factory.Sequence(lambda n: f"Nouveau{n}")
    job_title = "Comptable"
    department = "Comptabilité"
    job_title = "Comptable"
    subsidiary = factory.SubFactory(SubsidiaryFactory)
    site = factory.SubFactory(SiteFactory)
    manager = factory.SubFactory(DirectoryUserFactory)
    needs_laptop = True
    needs_screen = False
    needs_phone = False
    effective_date = factory.LazyFunction(
        lambda: datetime.date.today() + datetime.timedelta(days=10)
    )


class DepartureFactory(factory.django.DjangoModelFactory):
    class Meta:
        model = Movement

    kind = Movement.Kind.DEPART
    employee = factory.SubFactory(DirectoryUserFactory)
    effective_date = factory.LazyFunction(
        lambda: datetime.date.today() + datetime.timedelta(days=10)
    )
