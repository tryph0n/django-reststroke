import pytest
from django.apps import apps
from django.utils import translation


@pytest.mark.parametrize(
    ("language", "expected"),
    [("fr", "Approbations des actions d’agents"), ("en", "Agent action approvals")],
)
def test_reststroke_text_follows_the_active_language(language, expected):
    with translation.override(language):
        assert str(apps.get_app_config("reststroke").verbose_name) == expected
