"""The language of a screen: the click of the control, else the language of the start."""

from django.conf import settings
from django.http import HttpRequest
from django.middleware.locale import LocaleMiddleware
from django.utils import translation


class StartLanguageMiddleware(LocaleMiddleware):
    """Choose the language from the cookie of the control, never from the browser.

    Django reads the language of the browser (``Accept-Language``) before
    ``LANGUAGE_CODE``. An English browser on a French demo would then show
    French data under English screens, the mix that ``DEMO_LANGUAGE`` removes.
    The cookie is the one of this demo (``LANGUAGE_COOKIE_NAME``), which a demo
    of the other language does not read.
    """

    def process_request(self, request: HttpRequest) -> None:
        language = request.COOKIES.get(settings.LANGUAGE_COOKIE_NAME, "")
        try:
            language = translation.get_supported_language_variant(language)
        except LookupError:
            language = settings.LANGUAGE_CODE
        translation.activate(language)
        request.LANGUAGE_CODE = translation.get_language()
