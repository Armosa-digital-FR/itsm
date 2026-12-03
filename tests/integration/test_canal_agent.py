"""Canal « Agent » : ticket créé par un e-mail rédigé par l'agent Copilot Studio (FR-014g)."""

import pytest

from core.models import Settings
from helpdesk.mail.inbound import InboundMessage, handle_message
from helpdesk.models import Ticket
from helpdesk.services import stats
from tests.factories import DirectoryUserFactory, TicketFactory

pytestmark = pytest.mark.django_db
MAILBOX = "support@armosa.test"
SIGNATURE = "Demande rédigée avec l'assistant IT Armosa"


@pytest.fixture(autouse=True)
def conf():
    settings = Settings.load()
    settings.support_mailboxes = [MAILBOX]
    settings.internal_domains = ["armosa.test"]
    settings.save()
    DirectoryUserFactory(email="camille.martin@armosa.test")
    return settings


def message(n: int, *, html="", text="", headers=None, subject="Écran noir") -> InboundMessage:
    return InboundMessage(
        internet_message_id=f"<agent-{n}@armosa.test>",
        subject=subject,
        from_address="camille.martin@armosa.test",
        body_html=html,
        body_text=text,
        headers=headers or {},
        to_addresses=[MAILBOX],
    )


def channel(msg) -> str:
    return handle_message(msg, MAILBOX).ticket.channel


def test_signature_reconnue():
    # Outlook met une apostrophe typographique, un espace insécable, et la signature en HTML.
    html = (
        "<p>Mon écran reste noir.</p>"
        "<p>--<br>Demande rédigée avec l’assistant&nbsp;IT <b>Armosa</b></p>"
    )
    assert channel(message(1, html=html)) == Ticket.Channel.AGENT
    assert channel(message(2, text=f"Bonjour,\n\n{SIGNATURE.upper()}")) == Ticket.Channel.AGENT
    ticket = Ticket.objects.get(channel=Ticket.Channel.AGENT, description__icontains="noir")
    assert ticket.events.get(kind="creation").new_value == "agent (e-mail)"
    assert ticket.get_channel_display() == "Agent"


def test_en_tete_reconnu():
    assert channel(message(3, text="Bonjour", headers={"x-itsm-canal": "Agent"})) == "agent"


def test_e_mail_ordinaire():
    assert channel(message(4, text="Bonjour, mon écran reste noir.")) == Ticket.Channel.EMAIL
    assert channel(message(5, text="Demande rédigée avec l'assistant")) == Ticket.Channel.EMAIL


def test_signature_vide_desactive(conf):
    conf.agent_signature = ""
    conf.save()
    assert channel(message(6, text=f"Bonjour\n{SIGNATURE}")) == Ticket.Channel.EMAIL


def test_reponse_ne_change_pas_le_canal():
    ticket = TicketFactory(
        channel=Ticket.Channel.EMAIL, requester_email="camille.martin@armosa.test"
    )
    reply = message(7, text=f"Merci\n{SIGNATURE}", subject=f"RE: [{ticket.reference}] Écran")
    outcome = handle_message(reply, MAILBOX)
    assert outcome.ticket == ticket
    ticket.refresh_from_db()
    assert ticket.channel == Ticket.Channel.EMAIL


def test_statistiques_par_canal():
    channel(message(8, text=SIGNATURE))
    channel(message(9, text="Bonjour"))
    rows = next(b for b in stats.breakdowns(stats.period(30)) if b["title"] == "Par canal")["rows"]
    assert {(r["label"], r["count"]) for r in rows} == {("Agent", 1), ("E-mail", 1)}
