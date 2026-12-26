"""Post to the change page of a tool or of an agent, as a browser does.

The page carries the fingerprint of the values that it shows in a hidden field,
and a browser posts it back with the form.
"""

import re

_FIELD = re.compile(r'<input[^>]*name="page_fingerprint"[^>]*>')
_VALUE = re.compile(r'value="([^"]*)"')


def page_fingerprint(client, url):
    """Read the fingerprint of the page at ``url``, or None when it shows none.

    A page that the person may not change, or may not see, has no fingerprint.
    """
    field = _FIELD.search(client.get(url).content.decode())
    return _VALUE.search(field.group(0)).group(1) if field else None


def post_page(client, url, data, fingerprint=None, **extra):
    """Post ``data`` to the page at ``url`` with the fingerprint that it shows now.

    ``fingerprint`` is the one that an earlier ``page_fingerprint()`` read, for a
    save from a page that was opened before another change.
    """
    if fingerprint is None:
        fingerprint = page_fingerprint(client, url)
    if fingerprint is not None:
        data = {**data, "page_fingerprint": fingerprint}
    return client.post(url, data, **extra)
