import json

import pytest
from declarations import OPEN
from django.core.exceptions import ValidationError
from django.urls import reverse

from reststroke.models import Tool, ToolMarkEntry

pytestmark = pytest.mark.django_db

BROKEN = [
    pytest.param(["q"], id="not-a-mapping"),
    pytest.param({"q": "string"}, id="entry-not-a-mapping"),
    pytest.param({"q": {"type": "date"}}, id="type-not-in-the-list"),
    pytest.param({"q": {"type": "string", "required": "yes"}}, id="required"),
    pytest.param({"q": {"type": "string", "max_length": -1}}, id="max-length"),
    pytest.param({"q": {"type": "array", "allow_bidi": "no"}}, id="allow-flag"),
    pytest.param({"q": {"type": "integer", "target": True}}, id="target"),
    pytest.param({"q": {"type": "string", "maxLength": 5}}, id="unknown-key"),
    pytest.param({"q\x00": {"type": "string"}}, id="unstorable"),
]


@pytest.mark.parametrize("declaration", BROKEN)
def test_a_broken_declaration_is_not_saved_through_the_model(declaration):
    with pytest.raises(ValidationError) as raised:
        Tool.objects.create(server="docs", name="search", arguments=declaration)
    assert raised.value.message_dict["arguments"]
    assert not Tool.objects.exists()

    tool = Tool.objects.create(server="docs", name="search", arguments=OPEN)
    tool.arguments = declaration
    with pytest.raises(ValidationError):
        tool.save()
    tool.refresh_from_db()
    assert tool.arguments == OPEN


def change_in_admin(client, tool, declaration, mark):
    data = {"arguments": json.dumps(declaration)}
    if mark:
        data["sends_data_out"] = "on"
    url = reverse("admin:reststroke_tool_change", args=[tool.pk])
    return client.post(url, data)


@pytest.mark.parametrize("declaration", BROKEN[2:5])
def test_a_broken_declaration_in_the_admin_is_refused_with_what_breaks_it(
    admin_client, declaration
):
    tool = Tool.objects.create(server="docs", name="search", arguments=OPEN)

    response = change_in_admin(admin_client, tool, declaration, mark=False)

    assert response.status_code == 200
    errors = response.context["adminform"].form.errors["arguments"]
    assert len(errors) == 1
    assert "q" in errors[0]
    tool.refresh_from_db()
    assert (tool.arguments, tool.sends_data_out) == (OPEN, True)
    assert not ToolMarkEntry.objects.exists()


def test_a_good_declaration_in_the_admin_is_saved(admin_client):
    tool = Tool.objects.create(server="docs", name="search", arguments=OPEN)
    declaration = {"q": {"type": "string", "max_length": 5, "required": False}}

    assert (
        change_in_admin(admin_client, tool, declaration, mark=True).status_code == 302
    )

    tool.refresh_from_db()
    assert tool.arguments == declaration
