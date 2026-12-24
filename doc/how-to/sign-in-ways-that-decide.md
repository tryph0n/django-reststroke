# Choose the sign-in ways that may decide

reststroke writes no sign-in. A Django library of your project signs the people who decide in, for example through your identity provider, and reststroke checks only the right to decide. This page gives the libraries, the local emergency accounts that a host keeps, and the two settings that name the sign-in ways that may decide. The settings are in [Settings](../reference/settings.md#reststroke_person_sign_in_backends-and-reststroke_person_sign_in_check).

## Sign in through an identity provider

Each host has its own stack, and these libraries test their own flow against a provider, so reststroke does not ship one:

- [mozilla-django-oidc](https://mozilla-django-oidc.readthedocs.io/en/stable/installation.html), for OpenID Connect. Add its `SessionRefresh` middleware so that the library asks the provider again, see the limit below.
- [django-allauth](https://docs.allauth.org/en/latest/), for many providers.
- [djangosaml2](https://djangosaml2.readthedocs.io/), for SAML.
- [social-auth-app-django](https://python-social-auth.readthedocs.io/en/latest/configuration/django.html).
- `django.contrib.auth.middleware.RemoteUserMiddleware`, behind a login proxy: see the warning below.

Set `LOGIN_URL` to the sign-in of the library ([Install, step 3](../getting-started/install.md#3-include-the-urls)).

## Keep local emergency accounts

Keep a few local accounts that sign in with a password and do not depend on your identity provider, so that your technical team can still administer when the provider is down. Microsoft gives this practice for its own provider ([Microsoft Entra, manage emergency access admin accounts](https://learn.microsoft.com/en-us/entra/identity/role-based-access-control/security-emergency-access)):

- Keep at least two: *"Create two or more emergency access accounts."*
- Give each of them a second factor from its creation, for example `allauth.mfa` of django-allauth. OWASP: *"Require MFA for administrative or other high privileged users."* ([OWASP, Multifactor Authentication](https://cheatsheetseries.owasp.org/cheatsheets/Multifactor_Authentication_Cheat_Sheet.html#quick-recommendations)).
- Alert on each of their sign-ins: *"Monitor all sign-in and audit log activity for emergency access accounts with alerts to detect unnecessary or unauthorized use."* A receiver of the Django signal `user_logged_in` can send the alert: *"Sent when a user logs in successfully"* ([Django, `user_logged_in`](https://docs.djangoproject.com/en/6.1/ref/contrib/auth/#django.contrib.auth.signals.user_logged_in)).
- Use them to administer, not to decide: *"Use emergency access accounts only for emergency or 'break glass' scenarios where normal administrative accounts can't be used."*

The settings below refuse only their decisions on calls: these accounts keep the admin. A host whose decisions must go on while the provider is down can let them decide with a second factor, with the variant for django-allauth below.

## Name the sign-in ways that may decide

Without a setting, any Django sign-in decides, so a person who steals the local password of a person who decides can decide in their place, and so can an emergency superuser. Name the sign-in ways that may decide, and a decision from any other way is refused.

Django keeps in the session the backend that signed the person in: *"When a user logs in, the user's ID and the backend that was used for authentication are saved in the user's session"* ([Django, selecting the authentication backend](https://docs.djangoproject.com/en/6.1/topics/auth/default/#selecting-the-authentication-backend)).

### One backend for each way

When each sign-in way has its own backend, list the backends that may decide:

```python
RESTSTROKE_PERSON_SIGN_IN_BACKENDS = [
    "mozilla_django_oidc.auth.OIDCAuthenticationBackend"
]
```

A session that signed in with `ModelBackend` is then refused, and so is a session with no backend.

### django-allauth: one backend for every way

django-allauth gives each of its sign-ins, local password and identity provider alike, one backend, `allauth.account.auth_backends.AuthenticationBackend`. A list of backends cannot tell them apart. Its own records can: `get_authentication_records(request, user)` lists the ways of the session ([django-allauth 65.23.2, `authentication.py`](https://github.com/pennersr/django-allauth/blob/65.23.2/allauth/account/authentication.py)). Write a function of your project that reads them, and name it:

```python
# myproject/signin.py
from allauth.account.authentication import get_authentication_records


def may_decide(request):
    records = get_authentication_records(request, request.user)
    methods = {record["method"] for record in records}
    return (
        "socialaccount" in methods
        and "password" not in methods
        and not request.user.has_usable_password()
    )
```

```python
RESTSTROKE_PERSON_SIGN_IN_CHECK = "myproject.signin.may_decide"
```

The function takes the request and returns `True` when the sign-in may decide. Anything else, an error included, refuses the decision. The function runs in a savepoint, under the lock of the call: keep it short, and do not wait on the network in it. When both settings are set, a decision needs both to allow it.

A host whose decisions must go on while the provider is down can use this function instead. It also lets a local password decide when the sign-in had a second factor of `allauth.mfa`, for example for the emergency superusers:

```python
# myproject/signin.py
from allauth.account.authentication import get_authentication_records


def may_decide(request):
    records = get_authentication_records(request, request.user)
    methods = {record["method"] for record in records}
    if (
        "socialaccount" in methods
        and "password" not in methods
        and not request.user.has_usable_password()
    ):
        return True
    return "password" in methods and "mfa" in methods
```

The second branch needs `allauth.mfa` in `INSTALLED_APPS`: without it, no record has the method `mfa`, and only the provider decides. A browser that django-allauth trusts (`MFA_TRUST_ENABLED`) skips the second factor, so its sign-in writes no `mfa` record and is refused ([django-allauth 65.23.2, `mfa/stages.py`](https://github.com/pennersr/django-allauth/blob/65.23.2/allauth/mfa/stages.py#L28-L39)).

A sign-in with the local password alone gives a session that can change the account in the pages of django-allauth. With it, a person who steals that password can link their own account at the provider. They can also add a second factor of `allauth.mfa` to an account that has none: django-allauth asks for the password again, which they have. The provider branch of both functions above refuses an account that keeps a usable local password, so the link does not let that person decide. The variant still lets the password and the new second factor decide. So:

- Give each account that keeps a usable local password a second factor of `allauth.mfa` from its creation: the sign-in of django-allauth then never ends with the password alone, except in a browser that it trusts (`MFA_TRUST_ENABLED`, above), whose session can make new recovery codes with the password; the password and one of these codes then decide through the variant. So keep `MFA_TRUST_ENABLED` off when the variant is in use. OWASP: *"If the application provides multiple ways for a user to authenticate these should all require MFA, or have other protections implemented."* ([OWASP, Multifactor Authentication](https://cheatsheetseries.owasp.org/cheatsheets/Multifactor_Authentication_Cheat_Sheet.html#when-to-require-mfa)).
- Give an unusable password to each account that signs in only through the provider. django-allauth already does it for an account that it creates at a provider sign-up ([django-allauth 65.23.2, `socialaccount/adapter.py`](https://github.com/pennersr/django-allauth/blob/65.23.2/allauth/socialaccount/adapter.py#L156)); for an account made another way, call `set_unusable_password()`, then save the user ([Django, `set_unusable_password()`](https://docs.djangoproject.com/en/6.1/ref/contrib/auth/#django.contrib.auth.models.User.set_unusable_password)). Only such an account decides through the provider branch.
- To see each new link and each new second factor, send an alert from a receiver of the django-allauth signals `social_account_added` ([`socialaccount/signals.py`](https://github.com/pennersr/django-allauth/blob/65.23.2/allauth/socialaccount/signals.py#L17)), `authenticator_added` ([`mfa/signals.py`](https://github.com/pennersr/django-allauth/blob/65.23.2/allauth/mfa/signals.py#L17)) and `authenticator_reset` ([`mfa/signals.py`](https://github.com/pennersr/django-allauth/blob/65.23.2/allauth/mfa/signals.py#L31)), which new recovery codes send.

### Route every sign-in through django-allauth

django-allauth writes a record at each step of a sign-in, before the sign-in ends: *"having entries here does not imply that a user is fully signed in"* ([django-allauth 65.23.2, `record_authentication()`](https://github.com/pennersr/django-allauth/blob/65.23.2/allauth/account/internal/flows/login.py#L45-L50)). A Django login view that does not go through django-allauth can end a sign-in that django-allauth left halfway, and the records stay. For example, a person whose account has a second factor of `allauth.mfa` completes the step of the provider, leaves the step of the second factor, and posts their local password to the plain admin login or to a `LoginView`: the session is then theirs and still holds the record of the provider, and the second factor was never given. Both functions above refuse that session, but only through their test of `has_usable_password()`. Such a view also ends a sign-in with the local password alone, for an account with a second factor too, against the advice above. That session can make new recovery codes of `allauth.mfa` with the password, and the password with one of these codes then decides through the variant. The admin docs of django-allauth also say of the admin login: *"Two-factor authentication is not enforced."* ([django-allauth, admin](https://docs.allauth.org/en/latest/common/admin.html)). So:

- Point `LOGIN_URL` and `LOGOUT_REDIRECT_URL` to `"account_login"`, the sign-in of django-allauth.
- Keep no `LoginView` route, such as the `login` route of [Install, step 3](../getting-started/install.md#3-include-the-urls).
- In `urls.py`, before `admin.site.urls`, wrap the login of each `AdminSite`, for example `admin.site.login = secure_admin_login(require_GET(admin.site.login))`, with `secure_admin_login` from `allauth.account.decorators` and `require_GET` from `django.views.decorators.http` ([Django, `require_GET`](https://docs.djangoproject.com/en/6.1/topics/http/decorators/#django.views.decorators.http.require_GET)): the admin then sends a person who is not signed in to `LOGIN_URL`, and takes no password. `admin.site.urls` reads `admin.site.login` when it builds the URLs of the admin ([Django 6.1.4, `contrib/admin/sites.py`](https://github.com/django/django/blob/6.1.4/django/contrib/admin/sites.py#L277)). Without `require_GET`, a staff member who is already signed in can post the password of another account to the admin login and become that account: the functions above refuse the decisions of that session, but the switch itself stays open.

### What a refusal does

In the inbox and in the admin, a refused decision leaves the call as it was, shows the person a message, and writes an audit entry with the code `sign_in_way_not_allowed` and the person named ([Reason codes](../reference/reason-codes.md)). The rule binds a superuser too. The right to decide is checked first: a person with no right gets the answer of the right.

A test of your project sets the backend of the session with `client.force_login(user, backend="...")` ([Django, `Client.force_login()`](https://docs.djangoproject.com/en/6.1/topics/testing/tools/#django.test.Client.force_login)), with no provider and no network. With a setting set, a decision made with no request is refused too: the check fails closed.

## What does not decide

An agent key and the identity of the gate never decide a call, as before: no route of the gate calls `decide()`.

## Limits and warnings

- **A login proxy.** If you put a login proxy in front of Django, Django must not trust a header that a client can send. Django says, on `RemoteUserMiddleware`: *"must not be deployed in configurations where a client can supply the header"* ([Django, authentication using `REMOTE_USER`](https://docs.djangoproject.com/en/6.1/howto/auth-remote-user/)). Make the proxy remove that header from each request that comes from outside.
- **A person disabled at the provider.** A person whom you disable in your identity provider keeps an open Django session until it ends, unless the sign-in library asks the provider again (for example `SessionRefresh` of mozilla-django-oidc), or the provider ends the session itself. With django-allauth and OpenID Connect, the provider can end the Django sessions of a person by a back-channel logout to `/accounts/oidc/{id}/logout/backchannel/`, and *"Back-channel logout requires `allauth.usersessions` to be installed"* ([django-allauth, OpenID Connect](https://docs.allauth.org/en/latest/socialaccount/providers/openid_connect.html#back-channel-logout)). reststroke refuses an inactive user at each request, so deactivate the user in Django too, or shorten the session.
- **The sign-in itself.** The login factors, who may sign in and the settings of the provider are yours to manage; reststroke does not see them.
