"""Decide a waiting call of the demo through its decision page, as a person does.

The check of the Inspector (``scripts/demo_inspector.sh``) runs it in the web
container, where the database and the sign-in of the demo users are::

    python -m demo_checks.decide accept --origin-reference inspector-check-1700000000-42 \\
        --as bob@acme.example

It signs in with the password of the demo users, opens the decision page of the
call, reads its fingerprint and posts it, as the admin page of a browser does.
The exit code is 1 when the call is not found or the page refuses.
"""

import argparse
import os
import re
import sys

DEMO_PASSWORD = "demo"
# One of the hosts that the demo accepts (DJANGO_ALLOWED_HOSTS).
HOST = "127.0.0.1"


def decide_in_admin(client, call_pk, outcome, reason="", details=""):
    """Open the decision page of the call, then post it as a browser would.

    Args:
        client: A Django test client signed in as a person who may decide.
        call_pk: The primary key of the call.
        outcome: ``"accept"`` or ``"refuse"``.
        reason: The code of the button that the person presses to refuse.
        details: The text that the person writes with the refusal.

    Returns:
        The HTML of the decision page, as it was before the decision.
    """
    from django.urls import reverse

    url = reverse(f"admin:reststroke_call_{outcome}", args=[call_pk])
    page = client.get(url)
    assert page.status_code == 200, f"the decision page answers {page.status_code}"
    html = page.content.decode()
    hidden = re.search(r'name="fingerprint" value="([^"]*)"', html)
    assert hidden, "the decision page has no fingerprint"
    data = {"fingerprint": hidden.group(1), "reason": reason, "details": details}
    response = client.post(url, data)
    assert response.status_code == 302, f"the decision answers {response.status_code}"
    assert response.url == reverse("admin:reststroke_call_change", args=[call_pk])
    return html


def main(argv: list[str] | None = None) -> int:
    """Decide the waiting call of the command line; return the exit code."""
    parser = argparse.ArgumentParser(prog="python -m demo_checks.decide")
    parser.add_argument("outcome", choices=["accept", "refuse"])
    parser.add_argument("--origin-reference", required=True)
    parser.add_argument("--as", dest="person", required=True, metavar="EMAIL")
    args = parser.parse_args(argv)

    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
    import django

    django.setup()
    from django.test import Client

    from reststroke.models import Call
    from reststroke.statuses import CallStatus

    call = Call.objects.filter(
        origin_reference=args.origin_reference, status=CallStatus.PENDING
    ).first()
    if call is None:
        print(f"No waiting call with origin {args.origin_reference}", file=sys.stderr)
        return 1
    client = Client(HTTP_HOST=HOST)
    if not client.login(username=args.person, password=DEMO_PASSWORD):
        print(f"{args.person} cannot sign in", file=sys.stderr)
        return 1
    try:
        decide_in_admin(client, call.pk, args.outcome)
    except AssertionError as error:
        print(f"The decision failed: {error}", file=sys.stderr)
        return 1
    print(f"{args.person}: {args.outcome} call {call.pk}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
