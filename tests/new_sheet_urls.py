"""The test project, with three pages that load the new style sheet.

One page extends the base of the inbox, one the base of the admin, and one is a
page of the host on its own base. The decision page of the inbox loads it too.
A test reads the first. The two others are for a check of the sheet in a browser.
"""

from django.contrib import admin
from django.template.response import TemplateResponse
from django.urls import path
from django.views.generic import TemplateView
from testproject.urls import urlpatterns as host_patterns


def admin_page(request):
    context = {**admin.site.each_context(request), "title": "New sheet"}
    return TemplateResponse(request, "new_sheet/admin.html", context)


urlpatterns = [
    path(
        "new-sheet/inbox/", TemplateView.as_view(template_name="new_sheet/inbox.html")
    ),
    path("new-sheet/admin/", admin.site.admin_view(admin_page)),
    path("new-sheet/host/", TemplateView.as_view(template_name="new_sheet/host.html")),
    *host_patterns,
]
