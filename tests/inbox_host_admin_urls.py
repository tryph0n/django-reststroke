"""A URL conf of a host that serves the rules in an admin site of its own.

The site has the default name "admin", and the site of Django is not mounted.
"""

from django.contrib.admin import AdminSite
from django.urls import path
from inbox_no_logout_urls import urlpatterns as no_logout_patterns

from reststroke.admin.rules import RuleAdmin
from reststroke.models import Rule

host_site = AdminSite(name="admin")
host_site.register(Rule, RuleAdmin)

urlpatterns = [
    *(p for p in no_logout_patterns if getattr(p, "namespace", None) != "admin"),
    path("gestion/", host_site.urls),
]
