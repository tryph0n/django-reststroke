# Choose the sign-in ways that may decide

reststroke writes no sign-in. A Django library of your project signs the people who decide in, for example through your identity provider, and reststroke checks only the right to decide. This page gives the libraries, the simple route that needs no setting, and the two settings for a host that keeps local accounts. The settings are in [Settings](../reference/settings.md#reststroke-deciding-backends-and-reststroke-deciding-check).

## Sign in through an identity provider

Each host has its own stack, and these libraries test their own flow against a provider, so reststroke does not ship one:

- [mozilla-django-oidc](https://mozilla-django-oidc.readthedocs.io/en/stable/installation.html), for OpenID Connect. Add its `SessionRefresh` middleware so that the library asks the provider again, see the limit below.
- [django-allauth](https://docs.allauth.org/en/latest/), for many providers.
- [djangosaml2](https://djangosaml2.readthedocs.io/), for SAML.
- [social-auth-app-django](https://python-social-auth.readthedocs.io/en/latest/configuration/django.html).
- `django.contrib.auth.middleware.RemoteUserMiddleware`, behind a login proxy: see the warning below.

Set `LOGIN_URL` to the sign-in of the library ([Install, step 3](../getting-started/install.md#3-include-the-urls)).

## The simple route: no local password at all

When nobody signs in with a local password, no setting is needed, because every sign-in that remains is the one of your provider:

- Remove `django.contrib.auth.backends.ModelBackend` from `AUTHENTICATION_BACKENDS`, and keep no other backend that checks a password, so that Django accepts no password of its own.
- With django-allauth, set `SOCIALACCOUNT_ONLY = True`, which turns off its local sign-in pages ([django-allauth, configuration](https://docs.allauth.org/en/latest/socialaccount/configuration.html)). Two login views of Django still check a password through `AUTHENTICATION_BACKENDS`, the allauth backend included: the `login` route of [Install, step 3](../getting-started/install.md#3-include-the-urls) (`LoginView`) and the login of the Django admin. Do not keep that route: point `LOGIN_URL` and `LOGOUT_REDIRECT_URL` to the sign-in of django-allauth. Wrap the admin login with `admin.site.login = secure_admin_login(admin.site.login)` from `allauth.account.decorators`, so that the admin asks for the allauth sign-in first ([django-allauth, admin](https://docs.allauth.org/en/latest/common/admin.html)).

## When the host keeps local accounts

A host may keep a local account, for example an emergency administrator. Without a setting, any Django sign-in decides, so a person who steals the local password of a person who decides can decide in their place, and so can the emergency superuser. Name the sign-in ways that may decide, and a decision from any other way is refused.

Django keeps in the session the backend that signed the person in: *"When a user logs in, the user's ID and the backend that was used for authentication are saved in the user's session"* ([Django, selecting the authentication backend](https://docs.djangoproject.com/en/6.1/topics/auth/default/#selecting-the-authentication-backend)).

### One backend for each way

When each sign-in way has its own backend, list the backends that may decide:

```python
RESTSTROKE_DECIDING_BACKENDS = ["mozilla_django_oidc.auth.OIDCAuthenticationBackend"]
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
    return "socialaccount" in methods and "password" not in methods
```

```python
RESTSTROKE_DECIDING_CHECK = "myproject.signin.may_decide"
```

The function takes the request and returns `True` when the sign-in may decide. Anything else, an error included, refuses the decision. The function runs in a savepoint, under the lock of the call: keep it short, and do not wait on the network in it. When both settings are set, a decision needs both to allow it.

### What a refusal does

In the inbox and in the admin, a refused decision leaves the call as it was, shows the person a message, and writes an audit entry with the code `sign_in_way_not_allowed` and the person named ([Reason codes](../reference/reason-codes.md)). The rule binds a superuser too. The right to decide is checked first: a person with no right gets the answer of the right.

A test of your project sets the backend of the session with `client.force_login(user, backend="...")` ([Django, `Client.force_login()`](https://docs.djangoproject.com/en/6.1/topics/testing/tools/#django.test.Client.force_login)), with no provider and no network. With a setting set, a decision made with no request is refused too: the check fails closed.

## What does not decide

An agent key and the identity of the gate never decide a call, as before: no route of the gate calls `decide()`.

## Limits and warnings

- **A login proxy.** If you put a login proxy in front of Django, Django must not trust a header that a client can send. Django says, on `RemoteUserMiddleware`: *"must not be deployed in configurations where a client can supply the header"* ([Django, authentication using `REMOTE_USER`](https://docs.djangoproject.com/en/6.1/howto/auth-remote-user/)). Make the proxy remove that header from each request that comes from outside.
- **A person disabled at the provider.** A person whom you disable in your identity provider keeps an open Django session until it ends, unless the sign-in library asks the provider again (for example `SessionRefresh` of mozilla-django-oidc). reststroke refuses an inactive user at each request, so deactivate the user in Django too, or shorten the session.
- **The sign-in itself.** The login factors, who may sign in and the settings of the provider are yours to manage; reststroke does not see them.
