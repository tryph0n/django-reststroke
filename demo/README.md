# The reststroke demo

This file holds the steps of the demo that depend on how a person signs in. The other steps are in `CONTRIBUTING.md` (run the demo) and on the documentation site.

## Sign in with a second factor

By default each demo user signs in with an address and the password `demo`. With `DEMO_ALLAUTH_SIGN_IN=true` (`.env.example` lists the variable, off), every sign-in goes through django-allauth, the admin login included, and each demo account has a TOTP second factor (an authenticator app) from its creation: the password alone does not sign in, and the sign-in then asks for a code.

Turn it on in `.env` (`DEMO_ALLAUTH_SIGN_IN=true`: the server and the commands read it there; with Docker, `docker compose up -d web` passes it to `web`), then load the demo again and start the server:

```sh
uv run --locked --env-file .env python demo/manage.py seed_demo
uv run --locked --env-file .env python demo/manage.py runserver
```

With the setting on, `seed_demo` gives each demo user a factor and prints one `otpauth://` address for each. The keys are public, in `demo/billing/demo_data.py`, as the password is, and the addresses are the same at each run. Add each one to an authenticator app: paste the `secret` of the address as a key (time based, 6 digits, 30 seconds), or turn the address into a QR code with a tool of your choice. Then sign in at http://127.0.0.1:8000/accounts/login/ with the address and `demo`, and type the code of the app.

A new `seed_demo` run puts the same key back, so an app set up after the first run still works. With the setting off, `seed_demo` gives no factor and removes none, and the sign-in asks for none. The factor shows the practice; with public keys it protects nothing.

## Give a factor to an account made with `createsuperuser`

An account that `createsuperuser` makes has no factor. Give it one, with no page after a sign-in with its password:

```sh
uv run --locked --env-file .env python demo/manage.py add_totp_factor root@entreprise.example
```

The command prints a key and the `otpauth://` address to add to the app. It stops with an error that names the address, and changes nothing, when no account has that address or the account already has a factor.

## What changes with the setting on

With `DEMO_ALLAUTH_SIGN_IN=true`, the demo also sets `RESTSTROKE_DECIDING_CHECK` to `accounts.sign_in.may_decide`: the variant for django-allauth of the how-to "Choose the sign-in ways that may decide" in the reststroke docs. Only a sign-in with a password and a code of the second factor may decide a call, in the inbox and in the admin, a superuser included.

- An account that has no factor, for example an account of `createsuperuser` before its step, still signs in with its password. It keeps the access that it has, the admin included, but a decision is refused: the call stays as it was, the page says that this sign-in way may not decide, and the audit entry has the code `sign_in_way_not_allowed`. Give the account its factor (above), sign in again with the code, and it decides.
- A person who is not staff gets no admin page: the admin sends them to the admin login, which answers 403 (Forbidden) with no form. With the setting off, the admin login shows its form and says that the account may not open the page.
- `seed_demo` loads the same data and history as with the setting off. It turns the rule off only while it writes the history, because that history decides with no request; the rule is back as soon as the history is written, also on an error.
- The demo has no provider sign-in, so the provider branch of the function is proved by a test of its records, not by a sign-in.
- The demo shows the practice, not its protection: the password `demo` and the keys are public.

With the setting off (the default), no setting names the sign-in ways and every sign-in decides, as before.
