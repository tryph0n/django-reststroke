from django.apps import apps
from django.contrib.auth import get_user_model
from django.db import models

CASCADE_KEYS = {"TeamManager.person", "NotificationChoice.person"}


def keys_to_the_user_model():
    """Map "Model.field" to the delete rule of each key of reststroke to the user."""
    user_model = get_user_model()
    rules = {}
    for model in apps.get_app_config("reststroke").get_models():
        if model._meta.proxy or not model.__module__.startswith("reststroke."):
            continue
        for field in model._meta.get_fields():
            if (
                (field.many_to_one or field.one_to_one)
                and field.concrete
                and field.related_model is user_model
            ):
                rules[f"{model.__name__}.{field.name}"] = field.remote_field.on_delete
    return rules


def test_each_key_to_the_user_model_is_protect_except_the_two_the_guide_names():
    rules = keys_to_the_user_model()

    assert {k for k, rule in rules.items() if rule is models.CASCADE} == CASCADE_KEYS
    assert {k: rule for k, rule in rules.items() if k not in CASCADE_KEYS} == {
        k: models.PROTECT for k in rules.keys() - CASCADE_KEYS
    }
    assert len(rules) > len(CASCADE_KEYS)
