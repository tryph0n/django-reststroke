# Choose the sign-in ways that open reststroke

A Django library of your project signs the persons in; this page names the {term}`sign-in ways <sign-in way>` that open the pages of reststroke.

```{important}
With neither setting, any Django sign-in opens the pages of reststroke, as the rights allow. A stolen local password of a {term}`person who decides` or of an emergency {term}`superuser` can then decide.
```

## 1. Sign in through your identity provider

reststroke ships no sign-in: use one of these libraries, which test their flow against the providers.

| Library | For | Note |
| --- | --- | --- |
| [mozilla-django-oidc](https://mozilla-django-oidc.readthedocs.io/en/stable/installation.html) | OpenID Connect | Add its `SessionRefresh` middleware ([Limits](#limits)). |
| [django-allauth](https://docs.allauth.org/en/latest/) | many providers | One backend for every way: see [step 3](#django-allauth-one-backend-for-every-way). |
| [djangosaml2](https://djangosaml2.readthedocs.io/) | SAML | |
| [social-auth-app-django](https://python-social-auth.readthedocs.io/en/latest/configuration/django.html) | many providers | |
| `django.contrib.auth.middleware.RemoteUserMiddleware` | a login proxy | Read the login proxy in [Limits](#limits) first. |

Set `LOGIN_URL` to the sign-in of the library ([Install, the sign-in page](../getting-started/install.md#the-sign-in-page)).

## 2. Keep local emergency accounts

Keep a few local accounts with a password, so that your technical team can still administer when the provider is down. Microsoft gives this practice[^entra]:

- Keep at least two.
- Give each one a second factor from its creation, for example `allauth.mfa` of django-allauth[^mfa-admin].
- Alert on each of their sign-ins, for example from a receiver of the Django signal `user_logged_in`[^logged-in].
- Use them only when the normal accounts cannot be used.

With the function of step 3, a local password opens no page of reststroke, unless you keep its optional branch: a password with a second factor. During an outage of the provider, stop an agent in code ([Disable an agent](gate-and-agent.md#8-disable-an-agent)).

## 3. Name the sign-in ways

Name the ways that open the pages of reststroke: a session from any other way gets a 403 on each page, reading included. Django keeps in the session the backend that signed the person in[^backend]. The two settings are in [Settings](../reference/settings.md#reststroke_person_sign_in_backends).

### One backend for each way

When each sign-in way has its own backend, list the backends that open the pages:

```python
RESTSTROKE_PERSON_SIGN_IN_BACKENDS = [
    "mozilla_django_oidc.auth.OIDCAuthenticationBackend"
]
```

A session that signed in with `ModelBackend` is then refused, and so is a session with no backend.

### django-allauth: one backend for every way

django-allauth signs in every way with one backend, `allauth.account.auth_backends.AuthenticationBackend`, so a list of backends cannot tell the ways apart. The records of the session can[^records]: write a function that reads them, and name it:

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

- It takes the request and returns `True` when the sign-in opens the pages. Any other result refuses, and so does an error, with the log line [`sign_in_function_failed`](../reference/public-api.md#the-codes-of-the-events).
- It runs at each request of each page of reststroke, the state that a decision page fetches included. A decision asks it again in a savepoint, under the lock of the call. Keep it fast, with no wait on the network.
- With the recipe of step 6, it runs several times for each page of the admin.
- When both settings are set, a page needs both to allow it.

The optional branch needs `allauth.mfa` in `INSTALLED_APPS`, which writes the `mfa` records. A browser that django-allauth trusts (`MFA_TRUST_ENABLED`) skips the second factor, so its sign-in has no `mfa` record and is refused[^trust].

## 4. django-allauth: close the other ways in

A session signed in with the local password alone can change the account in the pages of django-allauth. A person who steals that password can:

- link their own account at the provider;
- add a second factor to an account that has none, since django-allauth asks only for the password again.

The provider branch refuses an account with a usable local password, so the link opens nothing; the optional branch lets the new second factor in. To close these ways:

1. Give each account that keeps a usable local password a second factor of `allauth.mfa` from its creation, so that no sign-in ends with the password alone[^all-ways].
2. Give an unusable password to each account that signs in only through the provider: django-allauth does it at a provider sign-up[^unusable]. For another account, call `set_unusable_password()` and save the user[^set-unusable].
3. Alert on each new link and each new second factor, from a receiver of these signals:

   | Signal | Sent when |
   | --- | --- |
   | `social_account_added`[^social-added] | an account at a provider is linked |
   | `authenticator_added`[^mfa-added] | a second factor is added |
   | `authenticator_reset`[^mfa-reset] | new recovery codes are made |

```{warning}
With the optional branch, keep `MFA_TRUST_ENABLED` off. The session of a trusted browser can make new recovery codes with the password alone. The password with one of these codes then passes the optional branch.
```

## 5. django-allauth: route every sign-in through it

A Django login view that does not go through django-allauth can let a person skip the second factor. Of the admin login, the django-allauth docs say: *"Two-factor authentication is not enforced."*[^admin] So send every sign-in to django-allauth.

```{warning}
django-allauth writes a record at each step of a sign-in, before it ends[^records-early]. Another login view can end a sign-in that django-allauth left halfway, and the records stay.
```

For example:

1. A person whose account has a second factor completes the step of the provider, then leaves the step of the second factor.
2. The person posts their local password to the plain admin login, or to a `LoginView`.
3. The session is now theirs, with the record of the provider and no second factor.

The function of step 3 refuses that session, but only through its test of `has_usable_password()`. Such a view also ends a sign-in with the local password alone. That session can make new recovery codes, and the password with one of them passes the optional branch.

To close these paths:

1. Send the sign-in and the sign-out to django-allauth, in the settings:

   ```python
   LOGIN_URL = "account_login"
   LOGOUT_REDIRECT_URL = "account_login"
   ```

2. Keep no `LoginView` route, such as the `login` route of [Install, step 3](../getting-started/install.md#quick-start). The next step replaces its `logout` route.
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

   The admin then sends a person who is not signed in to `LOGIN_URL`, and takes no password[^sites]. The inbox and its 403 page show their "Sign out" button for a URL named `logout`; with none, for the logout of the admin, only to a session that the admin site lets in.

```{important}
Keep `require_GET`: without it, a signed-in staff member can post the password of another account to the admin login and become that account.
```

## 6. Optional: bind the whole admin

reststroke binds only its own pages: the other pages of your admin stay open to a session of another way. The list "My actions" of the admin index and the delete page of an object of your project can show names of reststroke objects.

To bind the whole admin, let the admin site of your project call `sign_in_allowed_in_admin()`. It answers like `sign_in_allowed()`, except for the two decision URLs of a call, accept and refuse: their views check the sign-in way themselves, so that a refused decision POST reaches the audit:

```python
# myproject/admin.py
from django.contrib import admin

from reststroke.sign_in_ways import sign_in_allowed_in_admin


class SignInAdminSite(admin.AdminSite):
    def has_permission(self, request):
        return super().has_permission(request) and sign_in_allowed_in_admin(
            request, self
        )
```

```python
# myproject/apps.py
from django.contrib.admin.apps import AdminConfig


class SignInAdminConfig(AdminConfig):
    default_site = "myproject.admin.SignInAdminSite"
```

In `INSTALLED_APPS`, replace `"django.contrib.admin"` with `"myproject.apps.SignInAdminConfig"`[^default-site]. A session of another way then gets the admin login on each admin page except the accept and refuse pages of a call (below), also with `secure_admin_login` of step 5.

With the recipe, a decision POST in the admin from a session of another way gets the 403 page and the audit entry that it gets without the recipe, in the same cases. A GET of the accept page or the refuse page gets the 403 page and writes no entry. Each other refused admin page gets the admin login, a redirect that Django does not log, and writes no entry. The admin logout does not sign out that session, as the admin site refuses it, so no page shows that session its button "Sign out" unless a URL is named `logout`: name your sign-out `logout`, as step 5 does.

If your project already has its own admin site, for example `OTPAdminSite` of django-otp, subclass it in place of `admin.AdminSite`. That class holds the protection of your project, so reststroke does not take it over[^has-permission].

```{note}
With this recipe, a local emergency account opens the admin only if the settings allow its way.
```

## What a refusal does

Each kind of session gets this, a superuser too:

| Session | Page of the inbox | Page of the admin of reststroke |
| --- | --- | --- |
| Not signed in | The sign-in of `LOGIN_URL` | The admin login |
| Signed in a way that the settings allow | The page, as the rights allow | The page, as the rights allow |
| Signed in another way | A 403 page | A 403 page; the admin login for a person whom the admin site does not let in. With the recipe of step 6, the 403 page for the decision pages of a call only, and the admin login on each other page |

The 403 page is the same for each person and each URL, so it does not tell that a call exists. It sends no redirect to the sign-in. django-allauth would send a signed-in person back to the refused page, in a loop.

The page asks the person to sign out and to sign in again in an allowed way, so its header shows the button "Sign out" when its POST ends the session: for a URL named `logout`, else for the logout of the admin site when that site lets the session in. A host with neither gets no button; with the recipe of step 6 and no URL named `logout`, a person of another way gets none.

In the admin, the models of reststroke leave the index, the side menu and the autocomplete of a session of another way. The page of the app, `/admin/reststroke/`, answers 404, as Django does for an app with no model to show.

A refused decision POST leaves an {term}`audit entry` if the person may view the call, also in the admin with the recipe of step 6, where a GET of the accept or the refuse page gets the 403 page and the other refused admin pages get the admin login, which Django does not log. Another refused page writes none ([Reason codes](../reference/reason-codes.md)), and Django logs each 403 as a warning, with its path.

## Check that it works

In a test of your project, set the backend of the session with `client.force_login(user, backend="...")`[^force-login], with no provider and no network. A page of the inbox then answers 403 for a backend that the settings do not name.

## Limits

- **A login proxy.** Make the proxy remove the user header from each request that comes from outside. Django says of `RemoteUserMiddleware`: *"must not be deployed in configurations where a client can supply the header"*[^remote-user].
- **A person disabled at the provider.** That person keeps an open Django session until it ends, unless the sign-in library asks the provider again (`SessionRefresh` of mozilla-django-oidc). As reststroke refuses an inactive user at each request, deactivate the user in Django too, or shorten the session.
- **A back-channel logout.** With django-allauth and OpenID Connect, the provider can end the Django sessions of a person, through `allauth.usersessions`[^backchannel].
- **A page shown before the refusal.** It keeps its content until it reloads; its next request gets the 403.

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
[^sites]: `admin.site.urls` reads `admin.site.login` when it builds the URLs of the admin: [Django 6.1.4, `contrib/admin/sites.py`](https://github.com/django/django/blob/6.1.4/django/contrib/admin/sites.py#L277). On `require_GET`: [Django, `require_GET`](https://docs.djangoproject.com/en/6.1/topics/http/decorators/#django.views.decorators.http.require_GET).
[^default-site]: [Django 6.1, overriding the default admin site](https://docs.djangoproject.com/en/6.1/ref/contrib/admin/#overriding-the-default-admin-site).
[^has-permission]: Django protects the whole admin through this method: *"Returns True if the user for the given HttpRequest has permission to view at least one page in the admin site."* ([Django 6.1, `AdminSite.has_permission()`](https://docs.djangoproject.com/en/6.1/ref/contrib/admin/#django.contrib.admin.AdminSite.has_permission)). django-otp has its own: [django-otp 1.8.1, `OTPAdminSite.has_permission()`](https://github.com/django-otp/django-otp/blob/v1.8.1/src/django_otp/admin.py#L105-L110).
[^force-login]: [Django, `Client.force_login()`](https://docs.djangoproject.com/en/6.1/topics/testing/tools/#django.test.Client.force_login).
[^remote-user]: [Django, authentication using `REMOTE_USER`](https://docs.djangoproject.com/en/6.1/howto/auth-remote-user/).
[^backchannel]: *"Back-channel logout requires `allauth.usersessions` to be installed"*: [django-allauth, OpenID Connect](https://docs.allauth.org/en/latest/socialaccount/providers/openid_connect.html#back-channel-logout).
