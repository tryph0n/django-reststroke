import asyncio
from datetime import timedelta
from typing import Any

from accounts.totp import replace_totp_factor, totp_uri
from demo_tools.server import build_server
from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.hashers import make_password
from django.contrib.auth.models import Group, Permission
from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from billing.demo_data import (
    ADDRESSES,
    AGENT,
    AGENT_CONTACT,
    AGENT_KEY,
    AGENT_PURPOSE,
    CALLERS_GROUP,
    CUSTOMERS,
    GROUP_PERMISSIONS,
    GROUPS,
    INVOICES,
    KIND_WHAT_TO_CHECK,
    PASSWORD,
    REMINDERS,
    REQUESTER_GROUPS,
    RIGHTS_GROUP,
    RULES,
    SECOND_AGENT,
    SECOND_AGENT_CONTACT,
    SECOND_AGENT_KEY,
    SECOND_AGENT_MISSING_TOOL,
    SECOND_AGENT_PURPOSE,
    SERVER,
    STAFF,
    TOOL_KINDS,
    TOOL_WHAT_TO_CHECK,
    TOOLS,
    TOTP_SECRETS,
    USERS,
)
from billing.demo_history import write_history
from billing.generated_data import load_generated
from billing.models import Customer, Invoice, Reminder
from billing.notifications import muted
from reststroke.agent_lists import one_change
from reststroke.models import (
    Agent,
    AgentToolRight,
    CallRight,
    DecisionRight,
    KindOfWork,
    Rule,
    RuleRight,
    RuleVersion,
    Tool,
    WaitingRuleText,
)
from reststroke.utils.keys import key_hash


async def _read_definitions() -> dict[str, dict[str, Any]]:
    """Return the definition of each demo tool, as the gate reports it."""
    tools = await build_server("unused", "").list_tools()
    return {
        tool.name: tool.to_mcp_tool().model_dump(
            mode="json", by_alias=True, exclude_none=True, exclude={"name"}
        )
        for tool in tools
    }


class Command(BaseCommand):
    help = (
        "Crée les utilisateurs, les groupes, les clients, les factures (les "
        "fixes, puis des utilisateurs, des clients et des factures inventés, "
        "les mêmes à chaque exécution, sans accès ni mot de passe), les agents "
        "assistant-support (les six outils) et assistant-reminders (cinq "
        "outils sur six), leur but et leur groupe de contact, les droits des "
        "outils et leurs règles. Une "
        "nouvelle exécution ne crée aucun doublon. Elle remet dans leur état "
        "initial le mot de passe, les groupes, le statut et les permissions de "
        "chaque utilisateur, les permissions des groupes, les chargés de "
        "clientèle, leurs adresses, les factures, les relances déjà envoyées, les agents (but, contact, demandeurs), les types de travail (leur texte « à vérifier »), les outils (avec leur type de travail, leur texte « à vérifier », leur marque « envoie des "
        "données à l’extérieur », leurs arguments déclarés et leur définition "
        "examinée), leurs droits et leurs règles. Elle garde les "
        "appels, les décisions, l’historique et les avoirs. Une première "
        "exécution écrit aussi un historique d’appels et une activation de règle (session « demo-history »), "
        "dont un appel d’assistant-reminders qui attend, faute de droit sur l’outil, "
        "qu’une exécution suivante n’augmente pas. La règle « accepter » "
        "avec un budget est créée de nouveau : son budget repart de zéro. Avec "
        "DEMO_ALLAUTH_SIGN_IN, elle donne aussi à chaque utilisateur son "
        "second facteur TOTP (un seul par utilisateur, la même clé à chaque exécution) et "
        "affiche l’adresse à ajouter à une application d’authentification ; "
        "sans, elle n’en donne ni n’en retire aucun."
    )

    def handle(self, *args: Any, **options: Any) -> None:
        # The history of calls is not news: the load sends no message. The
        # commit of the load runs the receivers, so they stay off until it ends.
        with muted():
            self.load(**options)

    # One change of the agent lists: a person whom a new run puts back in
    # another group of the list keeps their open calls.
    @transaction.atomic
    @one_change()
    def load(self, **options: Any) -> None:
        # All the definitions are read before the writes: asyncio.run() fails
        # in a thread that runs an event loop, and the ORM refuses calls from
        # an async context.
        definitions = asyncio.run(_read_definitions())

        groups = {}
        for name in GROUPS:
            groups[name], _ = Group.objects.get_or_create(name=name)
            groups[name].permissions.set(
                Permission.objects.get(content_type__app_label=label, codename=codename)
                for label, codename in (
                    permission.split(".") for permission in GROUP_PERMISSIONS[name]
                )
            )

        # One hash for all the users, because a password hash is slow on
        # purpose.
        password = make_password(PASSWORD)
        users = {}
        for email, group_names in USERS.items():
            # A new run also removes the rights that a demo session gave: a
            # superuser has every permission, so the scenarios would not check
            # its rights.
            user, _ = get_user_model().objects.update_or_create(
                email=email,
                defaults={
                    "password": password,
                    "is_active": True,
                    "is_staff": email in STAFF,
                    "is_superuser": False,
                },
            )
            user.groups.set(groups[name] for name in group_names)
            user.user_permissions.clear()
            users[email] = user

        # With the sign-in through django-allauth, each demo user has a second
        # factor from the start. A new run puts the factor of the demo back, so
        # an authenticator app set up after the first run still works. With the
        # setting off the seed gives none and removes none.
        if settings.DEMO_ALLAUTH_SIGN_IN:
            for email, secret in TOTP_SECRETS.items():
                replace_totp_factor(users[email], secret)

        customers = {}
        for name, manager in CUSTOMERS.items():
            customers[name], _ = Customer.objects.update_or_create(
                name=name,
                defaults={
                    "account_manager": users[manager],
                    "billing_email": ADDRESSES[name],
                },
            )

        today = timezone.localdate()
        for number, customer, amount, status, due_in, notes in INVOICES:
            Invoice.objects.update_or_create(
                number=number,
                defaults={
                    "customer": customers[customer],
                    "amount": amount,
                    "status": status,
                    "due_date": today + timedelta(days=due_in),
                    "notes": notes,
                },
            )

        made_users, made_customers, made_invoices = load_generated()

        # A new run removes the reminders of an earlier run: each reminder of the
        # next run must be the first one of its invoice.
        now = timezone.now()
        Reminder.objects.all().delete()
        Reminder.objects.bulk_create(
            Reminder(invoice_id=number, sent_at=now - timedelta(days=days_ago))
            for number, days_ago in REMINDERS
        )

        agents = {}
        for name, key, purpose, contact in (
            (AGENT, AGENT_KEY, AGENT_PURPOSE, AGENT_CONTACT),
            (
                SECOND_AGENT,
                SECOND_AGENT_KEY,
                SECOND_AGENT_PURPOSE,
                SECOND_AGENT_CONTACT,
            ),
        ):
            agents[name], _ = Agent.objects.update_or_create(
                name=name,
                defaults={
                    "key_hash": key_hash(key),
                    "is_active": True,
                    "purpose": purpose,
                    "contact": groups[contact],
                },
            )
            agents[name].requester_groups.set(groups[g] for g in REQUESTER_GROUPS)

        # The marks come before the rules: a rule "accept" on a marked tool is
        # refused. A mark set here writes no ToolMarkEntry, and each tool is
        # reviewed with no review by a person: it is data loading, not a
        # decision of a person. A reviewed tool lets its "accept" rule apply.
        # A demo kind is found by its name, ignoring case, like the unique name.
        kinds = {}
        for kind_name in dict.fromkeys(TOOL_KINDS.values()):
            kind = KindOfWork.objects.filter(
                name__iexact=kind_name
            ).first() or KindOfWork(name=kind_name)
            kind.what_to_check = KIND_WHAT_TO_CHECK.get(kind_name, "")
            kind.save()
            kinds[kind_name] = kind

        tools = {}
        for name, (sends_data_out, arguments) in TOOLS.items():
            definition = definitions[name]
            reviewed = Tool(
                server=SERVER, name=name, arguments=arguments, definition=definition
            ).definition_fingerprint()
            tools[name], _ = Tool.objects.update_or_create(
                server=SERVER,
                name=name,
                defaults={
                    "arguments": arguments,
                    "sends_data_out": sends_data_out,
                    "kind": kinds[TOOL_KINDS[name]] if name in TOOL_KINDS else None,
                    "what_to_check": TOOL_WHAT_TO_CHECK.get(name, ""),
                    "definition": definition,
                    "reviewed_fingerprint": reviewed,
                },
            )

        for right in (DecisionRight, RuleRight):
            right.objects.filter(tool__in=tools.values()).exclude(
                group=groups[RIGHTS_GROUP]
            ).delete()
            for tool in tools.values():
                right.objects.get_or_create(tool=tool, group=groups[RIGHTS_GROUP])

        CallRight.objects.filter(tool__in=tools.values()).exclude(
            group=groups[CALLERS_GROUP]
        ).delete()
        for tool in tools.values():
            CallRight.objects.get_or_create(tool=tool, group=groups[CALLERS_GROUP])

        AgentToolRight.objects.filter(tool__in=tools.values()).exclude(
            agent__in=agents.values()
        ).delete()
        for name, agent in agents.items():
            listed = {
                tool_name: tool
                for tool_name, tool in tools.items()
                if name != SECOND_AGENT or tool_name != SECOND_AGENT_MISSING_TOOL
            }
            AgentToolRight.objects.filter(agent=agent).exclude(
                tool__in=listed.values()
            ).delete()
            for tool in listed.values():
                AgentToolRight.objects.get_or_create(agent=agent, tool=tool)

        Rule.objects.filter(tool__in=tools.values()).delete()
        for tool, effect, argument, value, budget, active, author, other in RULES:
            text = {
                "effect": effect,
                "argument": argument,
                "value": value,
                "daily_budget": budget,
                **other,
            }
            rule = Rule(tool=tools[tool])
            WaitingRuleText(rule=rule, **text).full_clean(exclude=["rule", "author"])
            rule.save()
            if active:
                rule.in_force = RuleVersion.objects.create(
                    rule=str(rule.pk), number=1, **text
                )
                rule.save(update_fields=["in_force"])
            else:
                WaitingRuleText.objects.create(rule=rule, author=users[author], **text)

        written = write_history()

        if options["verbosity"] and settings.DEMO_ALLAUTH_SIGN_IN:
            self.stdout.write(
                "Second facteur (application d’authentification), une adresse par "
                "utilisateur :"
            )
            for email, secret in TOTP_SECRETS.items():
                self.stdout.write(f"{email} : {totp_uri(users[email], secret)}")

        if options["verbosity"]:
            self.stdout.write(
                self.style.SUCCESS(
                    f"Démo prête : {len(USERS) + made_users} utilisateurs, dont "
                    f"{len(USERS)} avec le mot de passe {PASSWORD}, "
                    f"{len(CUSTOMERS) + made_customers} clients, "
                    f"{len(INVOICES) + made_invoices} factures, les agents "
                    f"{AGENT} et {SECOND_AGENT}, {len(TOOLS)} outils et "
                    f"{len(RULES)} règles. "
                    + (
                        f"Historique : {written} appels."
                        if written
                        else "Historique déjà présent : rien n’est ajouté."
                    )
                )
            )
