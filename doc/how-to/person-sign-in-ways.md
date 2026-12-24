# Choose the sign-in ways that open reststroke

reststroke writes no sign-in: a Django library of your project signs the persons in, and reststroke checks their rights. This page gives the libraries, the local emergency accounts to keep, and the two settings that name the sign-in ways that open the pages of reststroke.

```{important}
With neither setting, any Django sign-in opens every page of reststroke, as the rights allow. A person who steals the local password of a {term}`person who decides` can then decide in their place, and so can an emergency {term}`superuser`.
```

## 1. Sign in through your identity provider

Each host has its own stack, and these libraries test their own flow against a provider, so reststroke ships none:

| Library | For | Note |
| --- | --- | --- |
| [mozilla-django-oidc](https://mozilla-django-oidc.readthedocs.io/en/stable/installation.html) | OpenID Connect | Add its `SessionRefresh` middleware, so that it asks the provider again ([Limits](#limits)). |
| [django-allauth](https://docs.allauth.org/en/latest/) | many providers | One backend for every way: see [step 3](#django-allauth-one-backend-for-every-way). |
| [djangosaml2](https://djangosaml2.readthedocs.io/) | SAML | |
| [social-auth-app-django](https://python-social-auth.readthedocs.io/en/latest/configuration/django.html) | many providers | |
| `django.contrib.auth.middleware.RemoteUserMiddleware` | a login proxy | Read the login proxy in [Limits](#limits) first. |

Set `LOGIN_URL` to the sign-in of the library ([Install, step 3](../getting-started/install.md#3-include-the-urls)).

## 2. Keep local emergency accounts

Keep a few local accounts that sign in with a password and do not depend on your identity provider. Your technical team can then still administer when the provider is down. Microsoft gives this practice for its own provider[^entra]:

- Keep at least two.
- Give each one a second factor from its creation, for example `allauth.mfa` of django-allauth[^mfa-admin].
- Alert on each of their sign-ins. A receiver of the Django signal `user_logged_in` can send the alert[^logged-in].
- Use them only when the normal accounts cannot be used.

With a function that lets only the provider in (step 3), a local password opens no page of reststroke. During an outage of the provider, stop an agent in code, as [Disable an agent](gate-and-agent.md#8-disable-an-agent) says. A host whose persons must decide during an outage uses the optional branch of that function: a local password with a second factor.

## 3. Name the sign-in ways

Name the ways that open the pages of reststroke: a session from any other way gets a 403 on each page, reading included ([What a refusal does](#what-a-refusal-does)). Django keeps in the session the backend that signed the person in[^backend]. The two settings are in [Settings](../reference/settings.md#reststroke_person_sign_in_backends-and-reststroke_person_sign_in_check).

### One backend for each way

When each sign-in way has its own backend, list the backends that open the pages:

```python
RESTSTROKE_PERSON_SIGN_IN_BACKENDS = [
    "mozilla_django_oidc.auth.OIDCAuthenticationBackend"
]
```

A session that signed in with `ModelBackend` is then refused, and so is a session with no backend.

### django-allauth: one backend for every way

django-allauth signs in every way, local password and provider alike, with one backend: `allauth.account.auth_backends.AuthenticationBackend`. A list of backends cannot tell these ways apart, but the records of the session can[^records]. Write a function of your project that reads them, and name it:

```python
# myproject/signin.py
from allauth.account.authentication import get_authentication_records


def may_sign_in(request):
    records = get_authentication_records(request, request.user)
    methods = {record["method"] for record in records}
    if (
        "socialaccount" in methods
        and "password" not in methods
        and not request.user.has_usable_password()
    ):
        return True
    # Optional: a local password with a second factor of allauth.mfa, for
    # example for the emergency accounts. Without it: return False.
    return "password" in methods and "mfa" in methods
```

```python
RESTSTROKE_PERSON_SIGN_IN_CHECK = "myproject.signin.may_sign_in"
```

The function follows these rules:

- It takes the request and returns `True` when the sign-in opens the pages. Any other result refuses, and so does an error, with the log line [`sign_in_check_failed`](../reference/public-api.md#log-record-fields).
- It runs at each request of each page of reststroke, including the state that an open decision page fetches on its own. A decision asks it again in a savepoint, under the lock of the call. So keep it fast, and do not wait on the network in it.
- With the recipe of step 6, it runs several times for each page of the admin.
- When both settings are set, a page needs both to allow it.

The optional branch needs `allauth.mfa` in `INSTALLED_APPS`: without it, no record has the method `mfa`, and only the provider opens the pages. A browser that django-allauth trusts (`MFA_TRUST_ENABLED`) skips the second factor. Its sign-in then writes no `mfa` record and is refused[^trust].

## 4. django-allauth: close the other ways in

A sign-in with the local password alone gives a session that can change the account in the pages of django-allauth. With it, a person who steals that password can:

- link their own account at the provider;
- add a second factor of `allauth.mfa` to an account that has none: django-allauth asks for the password again, which they have.

The provider branch refuses an account that keeps a usable local password, so the link opens nothing. The optional branch still lets the password and the new second factor in. To close these ways:

1. Give each account that keeps a usable local password a second factor of `allauth.mfa` from its creation. The sign-in of django-allauth then never ends with the password alone[^all-ways].
2. Give an unusable password to each account that signs in only through the provider. django-allauth does it for an account that it makes at a provider sign-up[^unusable]. For an account made another way, call `set_unusable_password()`, then save the user[^set-unusable].
3. Send an alert on each new link and each new second factor, from a receiver of these signals of django-allauth:

   | Signal | Sent when |
   | --- | --- |
   | `social_account_added`[^social-added] | an account at a provider is linked |
   | `authenticator_added`[^mfa-added] | a second factor is added |
   | `authenticator_reset`[^mfa-reset] | new recovery codes are made |

```{warning}
With the optional branch, keep `MFA_TRUST_ENABLED` off. The session of a trusted browser can make new recovery codes with the password alone. The password with one of these codes then passes the optional branch.
```

## 5. django-allauth: route every sign-in through it

A Django login view that does not go through django-allauth can let a person skip the second factor. So send every sign-in, the admin login included, to django-allauth.

```{warning}
django-allauth writes a record at each step of a sign-in, before the sign-in ends[^records-early]. A Django login view that does not go through django-allauth can end a sign-in that django-allauth left halfway, and the records stay.
```

For example:

1. A person whose account has a second factor of `allauth.mfa` completes the step of the provider.
2. The person leaves the step of the second factor.
3. The person posts their local password to the plain admin login, or to a `LoginView`.
4. The session is now theirs. It still holds the record of the provider, and the second factor was never given.

The function of step 3 refuses that session, but only through its test of `has_usable_password()`. Such a view also ends a sign-in with the local password alone, against step 4. That session can make new recovery codes with the password, and the password with one of these codes then passes the optional branch. The django-allauth docs also say of the admin login: *"Two-factor authentication is not enforced."*[^admin]

To close these paths:

1. Send the sign-in and the sign-out to django-allauth, in the settings:

   ```python
   LOGIN_URL = "account_login"
   LOGOUT_REDIRECT_URL = "account_login"
   ```

2. Keep no `LoginView` route, such as the `login` route of [Install, step 3](../getting-started/install.md#3-include-the-urls). Its `logout` route gives way to the sign-out of django-allauth, in the next step.
3. In `urls.py`, wrap the login of each `AdminSite` before `admin.site.urls`, and name the sign-out of django-allauth `logout`:

   ```python
   from allauth.account import views as allauth_views
   from allauth.account.decorators import secure_admin_login
   from django.contrib import admin
   from django.urls import include, path
   from django.views.decorators.http import require_GET

   admin.site.login = secure_admin_login(require_GET(admin.site.login))

   urlpatterns = [
       path("admin/", admin.site.urls),
       path("accounts/logout/", allauth_views.logout, name="logout"),
       path("accounts/", include("allauth.urls")),
       # ...
   ]
   ```

   The admin then sends a person who is not signed in to `LOGIN_URL`, and takes no password: `admin.site.urls` reads `admin.site.login` when it builds the URLs of the admin[^sites]. The inbox shows its "Sign out" button only for a URL named `logout`.

```{important}
Keep `require_GET`. Without it, a staff member who is already signed in can post the password of another account to the admin login and become that account. The settings refuse the pages of that session, but the switch itself stays open.
```

## 6. Optional: bind the whole admin

reststroke binds only its own pages. The other pages of your admin stay open to a session whose way the settings do not allow, for example your page of the users. The list "My actions" of the admin index also shows the names of the objects that the person changed, reststroke objects included. The delete page of an object of your project can list, by name, the reststroke objects that go with it.

To bind the whole admin, let the admin site of your project call `sign_in_allowed()`:

```python
# myproject/admin.py
from django.contrib import admin

from reststroke.sign_in_ways import sign_in_allowed


class SignInAdminSite(admin.AdminSite):
    def has_permission(self, request):
        return super().has_permission(request) and sign_in_allowed(request)
```

```python
# myproject/apps.py
from django.contrib.admin.apps import AdminConfig


class SignInAdminConfig(AdminConfig):
    default_site = "myproject.admin.SignInAdminSite"
```

In `INSTALLED_APPS`, replace `"django.contrib.admin"` with `"myproject.apps.SignInAdminConfig"`[^default-site]. A session whose way the settings do not allow then gets the admin login on each page of the admin, also with `secure_admin_login` of step 5. An allowed session opens the admin as before.

With the recipe, a decision POST in the admin gets the admin login and writes no audit entry; in the inbox it is still audited.

The admin shows no sign-out button to that session, and its logout page does not sign it out. It signs out through the sign-out of your project, for example the `logout` route of step 5, which the 403 page of the inbox also offers.

If your project already has its own admin site, for example `OTPAdminSite` of django-otp, subclass it in place of `admin.AdminSite`. reststroke does not take over that class, because it holds the protection of your project[^has-permission].

```{note}
With this recipe, a local emergency account opens no page of the admin, unless the settings allow its way: for example through the optional branch of step 3.
```

## What a refusal does

The settings bind each page of the inbox and of the admin of reststroke, reading included, for a superuser too. Each kind of session gets this:

| Session | Page of the inbox | Page of the admin of reststroke |
| --- | --- | --- |
| Not signed in | The sign-in of `LOGIN_URL` | The admin login |
| Signed in a way that the settings allow | The page, as the rights allow | The page, as the rights allow |
| Signed in another way | A 403 page | A 403 page; the admin login for a person whom the admin site does not let in |

The 403 page is the same whatever the rights of the person and whether the object of the URL exists, so it does not tell that a call exists. It keeps the "Sign out" button when a URL is named `logout` (step 5). It sends no redirect to the sign-in: django-allauth sends a signed-in person from its sign-in page back to the refused page, so the redirect would loop.

In the admin, the models of reststroke leave the index, the side menu and the autocomplete of such a session. The page of the app, `/admin/reststroke/`, answers 404, as Django does for an app with no model to show.

A POST that accepts or refuses a call still reaches the check of the decision. The call stays as it was, and an {term}`audit entry` keeps the attempt, with the person named. Its {term}`reason code` is `sign_in_way_not_allowed`, or the code of the right when the right fails first ([Reason codes](../reference/reason-codes.md)). A person who may not view the call gets the same 403 and no entry, and with the recipe of step 6, a decision POST in the admin gets the admin login and no entry.

Another refused page writes no audit entry and no log line of reststroke. Django already logs each 403 as a warning, with its path.

The settings do not bind the routes of the gate. An agent key and the identity of the gate never decide a call, because no route of the gate calls `decide()`.

## Check that it works

In a test of your project, set the backend of the session with `client.force_login(user, backend="...")`[^force-login], with no provider and no network. A page of the inbox then answers 403 for a backend that the settings do not name. With a setting set, a decision made in code with no request is refused too: the check fails closed.

## Limits

- **A login proxy.** If you put a login proxy in front of Django, Django must not trust a header that a client can send. Django says, on `RemoteUserMiddleware`: *"must not be deployed in configurations where a client can supply the header"*[^remote-user]. Make the proxy remove that header from each request that comes from outside.
- **A person disabled at the provider.** A person whom you disable in your identity provider keeps an open Django session until it ends. This holds unless the sign-in library asks the provider again (for example `SessionRefresh` of mozilla-django-oidc), or the provider ends the session itself. reststroke refuses an inactive user at each request, so deactivate the user in Django too, or shorten the session.
- **A back-channel logout.** With django-allauth and OpenID Connect, the provider can end the Django sessions of a person by a back-channel logout to `/accounts/oidc/{id}/logout/backchannel/`. *"Back-channel logout requires `allauth.usersessions` to be installed"*[^backchannel].
- **A page shown before the refusal.** A page that the browser shows from before a refusal keeps what it shows until it reloads, because the server cannot take back a page that it sent. Its next request gets the 403.
- **The sign-in itself.** The login factors, who may sign in and the settings of the provider are yours to manage; reststroke does not see them.

[^entra]: [Microsoft Entra, manage emergency access admin accounts](https://learn.microsoft.com/en-us/entra/identity/role-based-access-control/security-emergency-access): *"Create two or more emergency access accounts."*; *"Monitor all sign-in and audit log activity for emergency access accounts with alerts to detect unnecessary or unauthorized use."*; *"Use emergency access accounts only for emergency or 'break glass' scenarios where normal administrative accounts can't be used."*
[^mfa-admin]: *"Require MFA for administrative or other high privileged users."*: [OWASP, Multifactor Authentication](https://cheatsheetseries.owasp.org/cheatsheets/Multifactor_Authentication_Cheat_Sheet.html#quick-recommendations).
[^logged-in]: *"Sent when a user logs in successfully"*: [Django, `user_logged_in`](https://docs.djangoproject.com/en/6.1/ref/contrib/auth/#django.contrib.auth.signals.user_logged_in).
[^backend]: *"When a user logs in, the user's ID and the backend that was used for authentication are saved in the user's session"*: [Django, selecting the authentication backend](https://docs.djangoproject.com/en/6.1/topics/auth/default/#selecting-the-authentication-backend).
[^records]: `get_authentication_records(request, user)` lists the ways of the session: [django-allauth 65.23.3, `authentication.py`](https://github.com/pennersr/django-allauth/blob/65.23.3/allauth/account/authentication.py).
[^trust]: [django-allauth 65.23.3, `mfa/stages.py`](https://github.com/pennersr/django-allauth/blob/65.23.3/allauth/mfa/stages.py#L28-L39).
[^all-ways]: *"If the application provides multiple ways for a user to authenticate these should all require MFA, or have other protections implemented."*: [OWASP, Multifactor Authentication](https://cheatsheetseries.owasp.org/cheatsheets/Multifactor_Authentication_Cheat_Sheet.html#when-to-require-mfa).
[^unusable]: [django-allauth 65.23.3, `socialaccount/adapter.py`](https://github.com/pennersr/django-allauth/blob/65.23.3/allauth/socialaccount/adapter.py#L156).
[^set-unusable]: [Django, `set_unusable_password()`](https://docs.djangoproject.com/en/6.1/ref/contrib/auth/#django.contrib.auth.models.User.set_unusable_password).
[^social-added]: [django-allauth 65.23.3, `socialaccount/signals.py`](https://github.com/pennersr/django-allauth/blob/65.23.3/allauth/socialaccount/signals.py#L17).
[^mfa-added]: [django-allauth 65.23.3, `mfa/signals.py`](https://github.com/pennersr/django-allauth/blob/65.23.3/allauth/mfa/signals.py#L17).
[^mfa-reset]: *"Emitted when an authenticator is reset (e.g. recovery codes regenerated)."*: [django-allauth 65.23.3, `mfa/signals.py`](https://github.com/pennersr/django-allauth/blob/65.23.3/allauth/mfa/signals.py#L31).
[^records-early]: *"having entries here does not imply that a user is fully signed in"*: [django-allauth 65.23.3, `record_authentication()`](https://github.com/pennersr/django-allauth/blob/65.23.3/allauth/account/internal/flows/login.py#L45-L50).
[^admin]: [django-allauth, admin](https://docs.allauth.org/en/latest/common/admin.html).
[^sites]: [Django 6.1.4, `contrib/admin/sites.py`](https://github.com/django/django/blob/6.1.4/django/contrib/admin/sites.py#L277). On `require_GET`: [Django, `require_GET`](https://docs.djangoproject.com/en/6.1/topics/http/decorators/#django.views.decorators.http.require_GET).
[^default-site]: [Django 6.1, overriding the default admin site](https://docs.djangoproject.com/en/6.1/ref/contrib/admin/#overriding-the-default-admin-site).
[^has-permission]: Django protects the whole admin through this method: *"Returns True if the user for the given HttpRequest has permission to view at least one page in the admin site."* ([Django 6.1, `AdminSite.has_permission()`](https://docs.djangoproject.com/en/6.1/ref/contrib/admin/#django.contrib.admin.AdminSite.has_permission)). django-otp has its own: [django-otp 1.8.1, `OTPAdminSite.has_permission()`](https://github.com/django-otp/django-otp/blob/v1.8.1/src/django_otp/admin.py#L105-L110).
[^force-login]: [Django, `Client.force_login()`](https://docs.djangoproject.com/en/6.1/topics/testing/tools/#django.test.Client.force_login).
[^remote-user]: [Django, authentication using `REMOTE_USER`](https://docs.djangoproject.com/en/6.1/howto/auth-remote-user/).
[^backchannel]: [django-allauth, OpenID Connect](https://docs.allauth.org/en/latest/socialaccount/providers/openid_connect.html#back-channel-logout).
