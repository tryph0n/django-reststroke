from django.apps import apps
from django.utils import translation


def test_reststroke_text_follows_the_active_language():
    with translation.override("fr"):
        assert (
            str(apps.get_app_config("reststroke").verbose_name)
            == "Approbations des actions d’agents"
        )
