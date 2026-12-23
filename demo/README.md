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
