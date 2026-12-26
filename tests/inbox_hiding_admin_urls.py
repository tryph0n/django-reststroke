"""A URL conf of a host whose admin hides every rule with ``get_queryset()``."""

from django.contrib.admin import AdminSite
from django.urls import path
from inbox_no_logout_urls import urlpatterns as no_logout_patterns

from reststroke.admin.rules import RuleAdmin
from reststroke.models import Rule


class HidingRuleAdmin(RuleAdmin):
    def get_queryset(self, request):
        return super().get_queryset(request).none()


hiding_site = AdminSite(name="admin")
hiding_site.register(Rule, HidingRuleAdmin)

urlpatterns = [
    *(p for p in no_logout_patterns if getattr(p, "namespace", None) != "admin"),
    path("gestion/", hiding_site.urls),
]
