"""The language control of the demo: French and English, from each screen."""

from html.parser import HTMLParser

import pytest
from demo_arrivals import make_waiting_call
from demo_totp import password_step, seed, sign_in_on  # noqa: F401
from demo_users import person, superuser
from django.core.cache import cache
from django.test import Client, override_settings
from django.urls import reverse
from test_demo_allauth_sign_in import ALLAUTH_ON

pytestmark = pytest.mark.django_db

EMAIL = "alice@acme.example"


class Forms(HTMLParser):
    """Collect the forms of the language control: action and fields of each."""

    def __init__(self):
        super().__init__()
        self.forms = []
        self.button_langs = []
        self.other_actions = []
        self.inside = False
        self.reading_button = False
        self.button_names = []

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "form" and attrs.get("class") != "demo-language":
            self.other_actions.append(attrs.get("action"))
        elif tag == "form":
            self.forms.append({"action": attrs["action"], "fields": {}})
            self.inside = True
        elif tag == "input" and self.inside and attrs["type"] == "hidden":
            self.forms[-1]["fields"][attrs["name"]] = attrs["value"]
        elif tag == "button" and self.inside:
            self.button_langs.append(attrs.get("lang"))
            self.reading_button = True

    def handle_data(self, data):
        if self.reading_button:
            self.button_names.append(data)
            self.reading_button = False

    def handle_endtag(self, tag):
        if tag == "form":
            self.inside = False


def control_of(response):
    """Return the form of the control, the language and the text of its button."""
    parser = Forms()
    parser.feed(response.content.decode())
    assert len(parser.forms) == 1
    return parser.forms[0], parser.button_langs[0], parser.button_names[0]


def sign_in_form_of(response):
    """Return the action of the sign-in form of the page."""
    parser = Forms()
    parser.feed(response.content.decode())
    return {"action": parser.other_actions[0]}


def click(client, response):
    """Post the form of the control, as a click on its button does."""
    form = control_of(response)[0]
    return client.post(form["action"], form["fields"])


def page_lang(response):
    """Return the lang attribute of the html element."""
    text = response.content.decode()
    start = text.index("<html")
    return text[start : text.index(">", start)].split('lang="')[1].split('"')[0]


@pytest.fixture
def inbox():
    client = Client()
    client.force_login(person(EMAIL))
    # The list sends a person to their own page.
    return client, client.get(reverse("reststroke_inbox:list")).url


@pytest.fixture
def decision():
    call = make_waiting_call()
    client = Client()
    client.force_login(person(EMAIL, call.tool))
    return client, reverse("reststroke_inbox:decision", args=[call.pk])


@pytest.fixture
def admin_home():
    client = Client()
    client.force_login(superuser(EMAIL))
    return client, reverse("admin:index")


@pytest.fixture
def admin_password_change(admin_home):
    client, _ = admin_home
    return client, reverse("admin:password_change")


@pytest.fixture
def django_sign_in():
    return Client(), reverse("login")


@pytest.fixture
def admin_login():
    return Client(), reverse("admin:login")


@pytest.fixture
def allauth_sign_in():
    cache.clear()
    with ALLAUTH_ON:
        yield Client(), reverse("account_login")


@pytest.fixture
def code_page(sign_in_on):  # noqa: F811
    seed(DEMO_ALLAUTH_SIGN_IN=True)
    client = Client()
    password_step(client, EMAIL)
    return client, reverse("mfa_authenticate")


@pytest.mark.parametrize(
    "page",
    [
        "inbox",
        "decision",
        "admin_home",
        "admin_password_change",
        "admin_login",
        "django_sign_in",
        "allauth_sign_in",
        "code_page",
    ],
)
def test_one_click_shows_the_same_page_in_the_other_language(page, request):
    client, url = request.getfixturevalue(page)

    french = client.get(url)
    offered = control_of(french)[1:]
    answer = click(client, french)
    english = client.get(url)

    assert (page_lang(french), offered) == ("fr", ("en", "English"))
    assert (answer.status_code, answer.url) == (302, url)
    assert page_lang(english) == "en"
    assert control_of(english)[1:] == ("fr", "Français")


def test_the_choice_stays_after_a_sign_out_and_for_a_year(inbox):
    client, url = inbox
    click(client, client.get(url))

    client.post(reverse("logout"))
    sign_in = client.get(reverse("login"))

    assert page_lang(sign_in) == "en"
    assert client.cookies["django_language_fr"]["max-age"] == 31536000


ENGLISH_START = override_settings(
    DEMO_LANGUAGE="en", LANGUAGE_CODE="en", LANGUAGE_COOKIE_NAME="django_language_en"
)


@pytest.mark.parametrize(
    ("start", "accept", "expected"),
    [
        pytest.param("fr", "en-GB,en;q=0.8", "fr", id="french-start-english-browser"),
        pytest.param("en", "fr-FR,fr;q=0.9", "en", id="english-start-french-browser"),
        pytest.param("fr", "de-DE,de;q=0.9", "fr", id="french-start-other-browser"),
        pytest.param("fr", None, "fr", id="french-start-no-language"),
    ],
)
def test_without_a_click_the_screens_are_in_the_language_of_the_start(
    start, accept, expected
):
    headers = {} if accept is None else {"headers": {"Accept-Language": accept}}

    with ENGLISH_START if start == "en" else override_settings():
        response = Client().get(reverse("login"), **headers)

    assert page_lang(response) == expected


def test_a_click_made_in_a_demo_of_the_other_language_has_no_effect():
    french_demo_click = Client()
    french_demo_click.cookies["django_language_fr"] = "fr"
    english_demo_click = Client()
    english_demo_click.cookies["django_language_en"] = "fr"

    with ENGLISH_START:
        ignored = french_demo_click.get(reverse("login"))
        counted = english_demo_click.get(reverse("login"))

    assert (page_lang(ignored), page_lang(counted)) == ("en", "fr")


@pytest.mark.parametrize(
    ("language", "app", "model", "labels", "help_text"),
    [
        pytest.param(
            "en",
            "Billing",
            "Invoices",
            ["Number", "Amount (€)", "Due date", "Paid"],
            "Required. The email address of the account, which is also its name.",
            id="english",
        ),
        pytest.param(
            "fr",
            "Facturation",
            "Factures",
            ["Numéro", "Montant (€)", "Échéance", "Payée"],
            "Obligatoire. L’adresse e-mail du compte, qui sert aussi de nom.",
            id="french",
        ),
    ],
)
def test_the_admin_texts_of_the_demo_are_in_the_language_of_the_screen(
    language, app, model, labels, help_text
):
    client = Client()
    client.force_login(superuser(EMAIL))
    client.cookies["django_language_fr"] = language

    home = client.get(reverse("admin:index")).content.decode()
    invoice = client.get(reverse("admin:billing_invoice_add")).content.decode()
    account = client.get(reverse("admin:accounts_user_add")).content.decode()

    assert app in home
    assert model in home
    assert all(label in invoice for label in labels)
    assert help_text in account


@pytest.mark.parametrize(
    ("route", "error"),
    [
        pytest.param(
            "login", "Enter a valid email address and password.", id="sign-in-page"
        ),
        pytest.param(
            "admin:login",
            "Enter the email address and password of an authorised account.",
            id="admin-login",
        ),
    ],
)
def test_the_sign_in_errors_are_in_english_on_an_english_screen(route, error):
    # The French texts are proved by test_demo_email_sign_in.py.
    client = Client()
    client.cookies["django_language_fr"] = "en"

    with override_settings(ROOT_URLCONF="config.urls"):
        response = client.post(
            reverse(route), {"username": "no@x.example", "password": "x"}
        )

    assert error in response.content.decode()


@pytest.mark.parametrize(
    ("page", "fields"),
    [
        pytest.param(
            "django_sign_in", {"username": "no@x.example", "password": "x"}, id="django"
        ),
        pytest.param(
            "allauth_sign_in", {"login": "no@x.example", "password": "x"}, id="allauth"
        ),
    ],
)
def test_the_switch_after_a_wrong_password_keeps_the_page_to_come_back_to(
    page, fields, request
):
    client, url = request.getfixturevalue(page)
    target = f"{url}?next=/inbox/calls/7/"

    form = sign_in_form_of(client.get(target))
    failed = client.post(form["action"], fields)

    assert control_of(failed)[0]["fields"]["next"] == target
