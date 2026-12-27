import pytest
from django.urls import reverse
from test_admin_call_pages import make_call
from tools import staff

pytestmark = pytest.mark.django_db

LIST = "admin:reststroke_call_changelist"


def found(client, text):
    response = client.get(reverse(LIST), {"q": text})
    assert response.status_code == 200
    return list(response.context["cl"].result_list)


@pytest.fixture
def calls():
    return make_call(1), make_call(2)


@pytest.mark.parametrize(
    "write",
    [
        lambda call: str(call.pk),
        lambda call: f"  {call.pk}\n",
        lambda call: str(call.stable_id),
        lambda call: str(call.stable_id).upper(),
        lambda call: call.stable_id.hex,
        lambda call: f" {call.stable_id} ",
    ],
    ids=["number", "number padded", "identifier", "upper", "no hyphens", "padded"],
)
def test_a_search_of_the_number_or_the_identifier_finds_only_that_call(
    admin_client, calls, write
):
    first, second = calls
    assert found(admin_client, write(second)) == [second]
    assert found(admin_client, write(first)) == [first]


@pytest.mark.parametrize(
    ("text", "names"),
    [
        ("tool-2", ["tool-2"]),
        ("server-1", ["tool-1"]),
        ("tool 2", ["tool-2"]),
        ("2 tool-2", ["tool-2"]),
        ("99999999999999999999999", []),
        pytest.param("9" * 4301, [], id="more digits than int() reads"),
        ("12345678-1234-1234-1234-12345678901", []),
        ("", ["tool-1", "tool-2"]),
    ],
)
def test_any_other_text_searches_as_before_and_gives_a_page(
    admin_client, calls, text, names
):
    assert sorted(call.tool_name for call in found(admin_client, text)) == names


def test_the_search_is_open_only_to_a_person_who_may_view_the_calls(client, calls):
    first = calls[0]
    client.force_login(staff("nobody", ()))
    assert client.get(reverse(LIST), {"q": str(first.pk)}).status_code == 403
    client.force_login(staff("viewer", ("view_call",)))
    assert found(client, str(first.stable_id)) == [first]


def test_the_page_of_a_call_shows_its_identifier_and_no_field_to_change_it(
    admin_client, calls
):
    first = calls[0]
    url = reverse("admin:reststroke_call_change", args=[first.pk])
    page = admin_client.get(url).content.decode()
    assert str(first.stable_id) in page
    assert 'name="stable_id"' not in page
    assert admin_client.post(url, {"stable_id": "x"}).status_code == 403
