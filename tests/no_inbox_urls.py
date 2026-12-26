"""A URL conf of a site that does not include the pages of the inbox."""

from testproject.urls import urlpatterns as test_urlpatterns

urlpatterns = [
    pattern for pattern in test_urlpatterns if str(pattern.pattern) != "inbox/"
]
