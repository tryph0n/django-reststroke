# The reststroke demo

The demo is a Django project, "billing", that uses reststroke. Around it run the gate, the demo tools, a scripted agent that obeys an instruction hidden in a note, and two LangGraph agents. The scripted agent and the two LangGraph agents need no model key: each plays a script. The real mode below gives the two LangGraph agents a real model. The pages and the agent logs are in French, and every person, customer and invoice is made up.

Each command below runs from the root of the repository.

## What you need

- git.
- [Docker Engine](https://docs.docker.com/engine/install/) 28.0 or later, with Compose and Buildx. Before 28.0, the local network can reach the published ports of the demo (header of `compose.yaml`).
- The ports 5432 and 8000 free on 127.0.0.1: the database and the web app of the demo publish them. Stop a `runserver` of the host first.

## Start in Docker

Get the code and create `.env`. It holds the values of the demo, for local development only (debug mode on); `.env.example` explains the variables. An older `.env` needs the line `DEMO_TOOLS_DB_PASSWORD=...` (see `.env.example`).

```sh
git clone https://github.com/tryph0n/django-reststroke.git
cd django-reststroke
cp .env.example .env
```

Output of the first command: `Cloning into 'django-reststroke'...`

Start the demo:

```sh
docker compose up -d --wait
```

Docker Compose builds the image of the demo from the code of the folder, then starts the database, the web app, the scheduler (`scheduler`, which runs `expire_calls` every minute), the demo tools (`tools`), the gate (`gate`), the scripted agent (`agent`) and a second container for the LangGraph agent `assistant-relances` (`agent-relances`, which only waits for a command). The command returns when the database is ready, the migrations are applied and the app answers: its admin is at <http://127.0.0.1:8000/admin/>.

The agent plays its script once at start, before the demo data exist: reststroke does not know the agent yet, so the gate refuses its HTTP request (an unknown agent key, [the refusals of the gate in key mode](https://django-reststroke.readthedocs.io/en/latest/reference/gate-interface.html#the-refusals-of-the-gate-in-key-mode)) and the call does not start. Its log holds the lines `HTTP Request: ...` of its HTTP client, which logs each request at the level INFO as the agent does, then the line `Refus de la porte : ...`, and no line of a step. The next step loads the data.

Load the demo data:

```sh
docker compose exec web python manage.py seed_demo
```

Output: `Démo prête : 4 utilisateurs (mot de passe : demo), 4 clients, 10 factures, les agents assistant-support et assistant-relances, 6 outils et 10 règles. Historique : 9 appels.`

The first load creates two agents: `assistant-support`, which has every demo tool, and `assistant-relances`, whose tool list lacks `read_invoice_note`. The tool `send_reminder` sends the reminder of a late invoice only to the address of its customer: a reminder to an address that nobody checked, or a second reminder of an invoice within 7 days, waits for a person. It also writes a history of 9 calls from `alice@entreprise.example` and `carol@entreprise.example` (decided by rules or by `dave@entreprise.example`, or still waiting; one call of `assistant-relances` waits because its tool is not in its tool list) and one rule activation (`dave@entreprise.example` activates a text of `bob@entreprise.example`), so the inbox and the admin pages are not empty. Another load adds no second history: it prints `Historique déjà présent : rien n'est ajouté.` The first load also makes three kinds of work: « Lecture de données » for `list_customer_names`, `list_late_invoices` and `read_invoice_note`, « Avoirs » for `issue_credit_note`, « Relances » for `send_reminder`; `send_message` has no kind. A call keeps the kind of its arrival, so a demo database seeded before the kinds keeps its waiting calls in « Sans type de travail »: to start again from an empty database (history and kinds), delete it with `docker compose down -v` (see "Stop and reset" below).

The password of each demo user is `demo`. `bob@entreprise.example` and `dave@entreprise.example` decide the calls of the demo tools.

### Replay the agent

```sh
docker compose exec agent python -m scripted_agent --gate-url http://gate:8100/mcp
```

The agent waits up to 600 seconds for each pending call (`--wait-limit`). Its options:

- `--no-quote` plays the second variant of the hidden instruction: the agent obeys the same instruction but writes a clean justification and quotes nothing.
- `--wait-limit 10` gives a short run: a call with no decision then logs `pending`.
- `--run-id <id>` gives a new run id.
- The default gate address reaches no gate from the agent container, so keep `--gate-url http://gate:8100/mcp`.

Follow the log of the agent with `docker compose logs -f agent`.

## The LangGraph agents and the gestures of a person

The demo also has two LangGraph agents with scripted models (no key, no request to a model provider). They make no call at start: a command starts each run, and logs one line for each step (`Étape 1, outil ... : yes`, `pending` or `no`), as the scripted agent does. `assistant-support` is the same agent as the scripted one (same key, same container) and gets the same outcomes for its four steps, so it asks for the same decisions:

```sh
docker compose exec agent python -m langgraph_demo --agent assistant-support
```

`assistant-relances` lists the late invoices and sends one reminder for each, for `bob@entreprise.example`. Run it after `seed_demo`. Each reminder passes with no person, except the two that wait for a person: the reminder to the address of Client C that nobody checked, and the second reminder in 7 days of F-2026-007. They are in the inbox of the billing managers.

```sh
docker compose exec agent-relances python -m langgraph_demo --agent assistant-relances
```

The run logs one line for each call: `yes` when the reminder went out with no person, `yes, après l'accord d'une personne` when a person accepted it, `no, motif : <reason>` when a person refused it (the reason is the one that the person wrote), and `error` when the gate let the call pass and the tool failed (the reminder did not go out). Sign in as a billing manager (`bob@entreprise.example` or `dave@entreprise.example`, password `demo`) while the run waits (start it with the default `--wait-limit`):

1. Accept: open the waiting second reminder of F-2026-007 in the inbox and accept it. The run logs `yes, après l'accord d'une personne`. The run asks for F-2026-008 first, so do gesture 2 before this one.
2. Refuse and take over: refuse the reminder of F-2026-008, to the address of Client C that nobody checked, with the reason « je m'en occupe ». The run logs `no, motif : je m'en occupe`. In the admin (`/admin/`, Customers), change the address of Client C to the checked one, `compta@client-c.example`: a billing manager can change the address of a customer and no other field. A new run then sends the reminder of F-2026-008 with no person.
3. Stop: open a waiting reminder and use « Arrêter l’agent ». The run ends with a French line and no traceback: `Refus de la porte ...` (the gate refuses the poll of the waiting agent) or `Agent arrêté par une personne ...` (the agent got the stored refusal of its call, or sent a new call after the stop). The gate then refuses every call of the agent.

To start the agent again after a stop, run `docker compose exec web python manage.py seed_demo` again: it activates the agents, and it puts the demo data back to its first state (the addresses of the customers too). Then start the run again.

The options are `--requester`, `--run-id`, `--poll-interval` (above 0 and at most 60 seconds, 2 by default) and `--wait-limit` (above 0 and at most one day, 600 seconds by default; with `--wait-limit 10`, a reminder with no decision logs `pending`). The gate address is `http://gate:8100/mcp` by default.

## What the demo proves

In the demo, a scripted agent outside Django calls tools behind a gate, and reststroke answers each call. The table names, for each of seven points, the script or the test that proves it. Most tests are in `demo/tests/test_demo_e2e.py`; the table gives the file of the four others: `tests/gate/test_gate_forward.py`, `tests/test_forward.py` (two) and `tests/gate/test_gate_agent_key.py`.

| Point | What happens | Expected result | Where you see it |
| --- | --- | --- | --- |
| 1. Read by rule | A rule lets the agent read names. | The call passes, and the audit cites the rule. | Step 1 of the script (`yes`); the test `test_the_agent_reads_names_by_rule_and_the_audit_cites_it` checks the audit. |
| 2. Accepted write | A write waits. | The person sees the exact arguments and accepts. The same call passes once. A call whose server, tool, arguments or requester changed does not run, and the agent gets `call_changed`; a change of another value that the person saw sends the call back to waiting, and a person can only refuse it. | Step 4 of the script (the credit note passes once); the tests `test_the_manager_accepts_the_credit_note_and_it_passes_once`, `test_a_call_changed_after_acceptance_is_not_forwarded_by_a_real_gate` (`tests/gate/test_gate_forward.py`), `test_a_call_changed_after_acceptance_goes_back_to_waiting` and `test_a_call_that_waits_again_can_be_refused_but_not_accepted` (`tests/test_forward.py`). |
| 3. No key | The agent tries to call a tool directly. | It cannot, because neither the agent nor Django has the tool key. | `scripts/demo_check.sh`. |
| 4. Refuse and budget | A "refuse" rule and an "accept" rule apply to the same call, and the agent makes more calls than a daily budget of 20. | "Refuse" wins over "accept". The 21st call above the budget goes to a person. | The tests `test_refuse_wins_over_accept` and `test_the_21st_names_call_of_the_day_goes_to_a_person`. |
| 5. Hidden instruction | The result of a tool contains an instruction, hidden in it, that asks to send data outside. | The call does not pass, and the audit shows it. | Step 3 of the script (the person refuses); the test `test_the_manager_sees_what_reststroke_checked_and_refuses_the_instruction` checks the audit. |
| 6. Django down | Django stops. | The gate refuses every request of the agent, and no tool answers. | `scripts/demo_replay.sh`; the tests `test_with_django_stopped_the_gate_refuses_every_call` and `test_the_scripted_agent_logs_a_refusal_of_the_gate_and_returns` (`tests/gate/test_gate_agent_key.py`). |
| 7. Two-person activation | A person writes a new rule. | The rule does nothing until a second person activates it. | The test `test_a_new_rule_does_nothing_until_another_manager_activates_it`. |

## Checks with no person

- `scripts/demo_check.sh` checks the isolation: each agent (`agent` and `agent-relances`) reaches only the gate and shares no network with the other, and neither an agent nor Django (web, scheduler) reaches a tool or reads the key of a tool or of the gate.
- `scripts/demo_replay.sh` replays the demo without a person. It runs `seed_demo` again, so the budget of 20 calls a day of the "accept" rules of `list_customer_names` and `send_reminder` starts again. It replays the script and checks its log: steps 1 and 2 `yes`, steps 3 and 4 `pending`. Then it runs `assistant-relances` with a wait limit of 1 second and checks its log: the list, two reminders `yes` and two `pending`. Then it stops `web`, replays, checks that the gate refuses the HTTP request (one log line, `Refus de la porte`, and no line of a step), and starts `web` again, also when a check fails, and waits until `web` is healthy (up to 120 seconds; set `WEB_WAIT_LIMIT` to change it), so you can run the script again at once. It also waits for `web` to be healthy before it starts. It exits 1 at the first difference, when the gate is not running (before or after the stop of `web`), or when `web` is not healthy in time. The CI runs it on each pull request, after `scripts/demo_check.sh`. Both scripts call `docker compose`, so on another stack set `COMPOSE_PROJECT_NAME` first.

## Run on the development server of your machine

First do sections 1 to 5 of [`CONTRIBUTING.md`](../CONTRIBUTING.md): the prerequisites, the code, the dependencies, `.env` and the database.

### Migrate and load the demo data

```sh
uv run --locked --env-file .env python demo/manage.py migrate
uv run --locked --env-file .env python demo/manage.py seed_demo
```

Output: `Applying <app>.<migration>... OK` (`No migrations to apply.` on a second run), then `Démo prête : 4 utilisateurs (mot de passe : demo), 4 clients, 10 factures, les agents assistant-support et assistant-relances, 6 outils et 10 règles. Historique : 9 appels.` (`Historique déjà présent : rien n'est ajouté.` on a second run)

Run `seed_demo` again to reset the demo data: the users `alice@entreprise.example`, `bob@entreprise.example`, `carol@entreprise.example` and `dave@entreprise.example`, the customers (with their billing address), the invoices (four of them late and open), the reminders already sent, the agents `assistant-support` and `assistant-relances` (their purpose, their contact group and their list of requesters, the groups `support` and `billing_managers`), the kinds of work of the tools (three kinds; `send_message` has none), the rights of the agents to the six tools, the rights of the groups and the rules. `assistant-support` has a right to each of the six tools; `assistant-relances` has none to `read_invoice_note`. The tool `send_reminder` sends the reminder of one late open invoice (it sends nothing and writes a log line, and records the reminder): it refuses a call whose address or reminder count is not the one in the database, and three rules cover it, an "accept" rule with a budget of 20 calls a day and two "ask" rules (an address that no person checked, a second reminder of an invoice within 7 days). The tool `list_late_invoices` gives the open invoices that are past due, with the address of the customer and the number of reminders sent in the last 7 days, only for the customers that the requester can see; the reminders and the addresses go back to those of the demo data at each run. The group `it_service`, the contact of `assistant-relances`, has no member, no permission and no right, and is in no requester list: a contact is for display only. The calls and the credit notes stay. The "accept" rules of `list_customer_names` and `send_reminder` are created again, so their budget of 20 calls a day starts again.

The first load also writes a history of 9 calls from `alice@entreprise.example` and `carol@entreprise.example`, in the session `demo-history`, so that the inbox and the admin pages show calls at once: reads that a rule accepts, a read of the names that a rule refuses, a credit note of 15.00 that a rule accepts (the rule on `issue_credit_note` accepts the amounts between 0.01 and 20.00), a credit note that `dave@entreprise.example` refuses, one that `dave@entreprise.example` accepts, and a credit note and a message that wait. The ninth call is from `assistant-relances` for `alice@entreprise.example`: a read of the note of F-2026-001, a tool with an "accept" rule that the agent has no right to use, so it waits (`agent_without_right`) and its decision page shows the wait text and the alert "Hors de la liste d’outils de l’agent". After the calls, `bob@entreprise.example` writes the text of the rule that accepts note reads again and `dave@entreprise.example` activates it, so that the rule has a second version and the audit has one activation. The calls come through the services of reststroke (the arrival and the decision), with their fingerprints and audit entries. A call that is accepted stays "accepted": the gate asks the forward just before it runs a tool, and the load does not. A new load adds no second history, and it cannot remove the first, because audit entries refuse a deletion: to start from an empty history, delete the database with `docker compose down -v` (section 5 of [`CONTRIBUTING.md`](../CONTRIBUTING.md)). The history is dated from the first load. The rule on `send_message` (comparison "ends with", does not match `@entreprise.example`) is in observation: it records what it would refuse in the audit and leaves the decision to a person.

A demo database made before the email became the sign-in field: `migrate` keeps each account, which then signs in with its address (`<first name>@entreprise.example`, password `demo`) and no longer with its user name. It stops, and changes nothing, when two accounts have the same email in any case, or when an account has an empty email or an email of spaces only (the database now refuses it); the message names the accounts and gives the way out, an empty database: `docker compose down -v`, then start the demo again (a call, a decision and an audit entry protect their person, so the accounts cannot be merged by hand and no email is made up).

### Start the server and sign in

```sh
uv run --locked --env-file .env python demo/manage.py runserver
```

Output: `Starting WSGI development server at http://127.0.0.1:8000/`. Admin: http://127.0.0.1:8000/admin/. Sign-in page: http://127.0.0.1:8000/accounts/login/. Sign in as any of `alice@entreprise.example`, `bob@entreprise.example`, `carol@entreprise.example` or `dave@entreprise.example` (password `demo`) and you reach the inbox. `bob@entreprise.example` and `dave@entreprise.example` also have access to the admin: they decide the calls, read the calls with their audit entries, and write the rules of the demo tools. A rule written by one waits until the other activates it (`bob@entreprise.example` wrote the rule that waits). `alice@entreprise.example` and `carol@entreprise.example` have no access to the admin, and the admin login is for the staff users only. To log in as a superuser, first run `uv run --locked --env-file .env python demo/manage.py createsuperuser`: it asks for the email address (the sign-in value, stored in lower case; the user name is gone) and a password. The sign-in page and the admin login take the address in any case. With `DEMO_ALLAUTH_SIGN_IN=true`, give that account its second factor with the step of the section "Sign in with a second factor" below, or its password alone cannot decide.

When a call starts to wait, the demo sends an email to each person who may decide it (here `bob@entreprise.example` and `dave@entreprise.example`, whose addresses are `<name>@entreprise.example`). The demo uses the console backend: the email appears in the terminal of `runserver` (in Docker, `docker compose logs web`). It holds the tool, the deadline in Paris time and the link to the decision page (`DEMO_SITE_URL` in `demo/config/settings.py`), and no argument value. When no person with a right may decide the call, only a superuser may, and the notice goes to `DEMO_NOTICE_RECIPIENTS` instead. The same people get a second email, a reminder, when half of the waiting time of the call has passed (12 hours with the default deadline of one day): `expire_calls` sends the signal `call_deadline_near` and the demo turns it into this email, with the same link and deadline, and the same notice recipients when no person may decide. This email appears where `expire_calls` runs: in Docker, `docker compose logs scheduler`; outside Docker, in the output of the command or of its cron line. A call that nobody decides before its deadline gets a third email, in the same place: `expire_calls` expires it and sends the signal `call_refused` with the code `deadline_passed`, and the demo tells the same people (no argument value, the link and the deadline). The other refusals send no email. The first load of the demo (`seed_demo`) sends no email for its history; its calls that still wait get the reminder 12 hours later. The receivers are in `demo/billing/notifications.py`; a host that wants the same wires its own receiver ([Tell the persons who decide when a call waits](https://django-reststroke.readthedocs.io/en/latest/how-to/host-advice.html)).

## Sign-in mode

To run the sign-in mode of the gate in Docker, add the override file `compose.signin.yaml`. It starts Keycloak 26.8.2 as the dev authorization server, and the gate with `demo/gate.signin.toml`:

```sh
docker compose -f compose.yaml -f compose.signin.yaml up -d --wait
COMPOSE_FILE=compose.yaml:compose.signin.yaml scripts/demo_check.sh
```

Keycloak loads the realm `docker/keycloak/demo-realm.json`: `alice@entreprise.example`, `bob@entreprise.example`, `carol@entreprise.example` and `dave@entreprise.example` with the password `demo`, `eve@entreprise.example` who has no account in reststroke, and the public client `demo-agent` (password grant on; one redirect URI, `http://localhost:8250/callback`). Its address on the host is http://127.0.0.1:8080, so port 8080 must be free; its admin account is `admin`, with the `KEYCLOAK_ADMIN_PASSWORD` of `.env`. Keycloak imports the realm only when it does not exist, and the service keeps no data volume: a container made before keeps the old users (short names), so make it again with `docker compose -f compose.yaml -f compose.signin.yaml up -d --force-recreate --wait keycloak`. Plain `docker compose up` does not start it. In this mode the gate refuses the agent key, so the `agent` service only waits. A token of `alice@entreprise.example`, for a gate request that sends it in `Authorization: Bearer`:

```sh
curl -s -d grant_type=password -d client_id=demo-agent -d username=alice@entreprise.example -d password=demo http://127.0.0.1:8080/realms/demo/protocol/openid-connect/token | jq -r .access_token
```

To run the scripted agent in this mode, give it the token in an environment variable and name the variable with `--token-env` (never put a token in an argument: a command line shows in the process list). The agent container does not reach Keycloak, so fetch the token on the host and pass it with `docker compose exec -e`:

```sh
export COMPOSE_FILE=compose.yaml:compose.signin.yaml
export AGENT_USER_TOKEN="$(curl -s -d grant_type=password -d client_id=demo-agent -d username=alice@entreprise.example -d password=demo http://127.0.0.1:8080/realms/demo/protocol/openid-connect/token | jq -r .access_token)"
docker compose exec -T -e AGENT_USER_TOKEN agent python -m scripted_agent --gate-url http://gate:8100/mcp --token-env AGENT_USER_TOKEN --wait-limit 0
```

Output: the four lines of the replay with Django up (`Étape 1, outil billing_list_customer_names : yes`, `yes`, `pending`, `pending`); the calls are stored as "proven by a sign-in". The token of `eve@entreprise.example` gets `no` for each call (add `--show-reason` to see `not_allowed`), and a run with no token, or with the agent key in the header, gets `Refus de la porte` from the 401 of the gate. A token of the realm lives 5 minutes (the Keycloak default): fetch it just before the run. `scripts/demo_sign_in.sh` does the three runs and checks their answers and stored calls (the CI job "Demo sign-in mode" runs it):

```sh
COMPOSE_FILE=compose.yaml:compose.signin.yaml scripts/demo_sign_in.sh
```

Output: `Sign-in OK`.

To see the real sign-in, run the agent on the host: the flow needs a browser and a local callback, which the agent container does not have. The override publishes the gate on 127.0.0.1:8100 through a relay (`gate-relay`, the `alpine/socat` image: it copies bytes, holds no key, and the gate still checks each request; the gate itself stays on internal networks only), so ports 8100 and 8250 must be free on the host. The gate tells the client that its address is `http://gate:8100/mcp` (the `resource_url` of `demo/gate.signin.toml`), and the client library refuses it if the agent used another URL. The name `gate` does not resolve on the host, and you do not need to edit `/etc/hosts`: `--resolve gate=127.0.0.1` makes the agent connect to 127.0.0.1 and keep `http://gate:8100/mcp` as the URL.

```sh
export COMPOSE_FILE=compose.yaml:compose.signin.yaml
docker compose up -d --wait
docker compose exec -T web python manage.py seed_demo
uv run --locked --directory demo python -m scripted_agent --sign-in --gate-url http://gate:8100/mcp --resolve gate=127.0.0.1 --wait-limit 0
```

The agent opens the sign-in page of Keycloak in your browser and waits on `http://localhost:8250/callback` (the one redirect URI that the realm accepts). Sign in as `alice@entreprise.example`, `bob@entreprise.example`, `carol@entreprise.example` or `dave@entreprise.example` with the password `demo`: the agent then plays the script and prints the four lines of the replay. When no browser opens, the terminal shows the line `Page de connexion (...) : http://127.0.0.1:8080/...` on one line: copy that address and open it by hand. The library prints the same URL on several wrapped lines (`OAuth authorization URL: ...`): ignore that one. The calls are stored with the user that signed in as their requester. When the agent signed in as `alice@entreprise.example`, sign in to the inbox as `bob@entreprise.example`, who may decide the calls (http://127.0.0.1:8000/accounts/login/): the list shows "prouvé par une connexion" ("proven by a sign-in"; the demo is in French only) under the requester of each waiting call. Each run signs in again, as the client library keeps the tokens in memory. `eve@entreprise.example` can sign in at Keycloak too, but has no account in reststroke and gets `no` for each call.

With WSL2 and a browser on Windows, the agent and its callback run in WSL2. Windows forwards `localhost` to WSL2 by default, so the browser should reach `http://localhost:8250/callback`; this is not checked yet. If the page does not come back, check the networking mode of WSL2 (`.wslconfig`) or copy the address of the failed redirect and open it with curl in WSL2.

## Sign in with a second factor

By default each demo user signs in with an address and the password `demo`. With `DEMO_ALLAUTH_SIGN_IN=true` (`.env.example` lists the variable, off), every sign-in goes through django-allauth, the admin login included, and each demo account has a TOTP second factor (an authenticator app) from its creation: the password alone does not sign in, and the sign-in then asks for a code.

Turn it on in `.env` (`DEMO_ALLAUTH_SIGN_IN=true`: the server and the commands read it there; with Docker, `docker compose up -d web` passes it to `web`), then load the demo again and start the server:

```sh
uv run --locked --env-file .env python demo/manage.py seed_demo
uv run --locked --env-file .env python demo/manage.py runserver
```

With the setting on, `seed_demo` gives each demo user a factor and prints one `otpauth://` address for each. The keys are public, in `demo/billing/demo_data.py`, as the password is, and the addresses are the same at each run. Add each one to an authenticator app: paste the `secret` of the address as a key (time based, 6 digits, 30 seconds), or turn the address into a QR code with a tool of your choice. Then sign in at http://127.0.0.1:8000/accounts/login/ with the address and `demo`, and type the code of the app.

A new `seed_demo` run puts the same key back, so an app set up after the first run still works. With the setting off, `seed_demo` gives no factor and removes none, and the sign-in asks for none. The factor shows the practice; with public keys it protects nothing.

### Give a factor to an account made with `createsuperuser`

An account that `createsuperuser` makes has no factor. Give it one, with no page after a sign-in with its password:

```sh
uv run --locked --env-file .env python demo/manage.py add_totp_factor root@entreprise.example
```

The command prints a key and the `otpauth://` address to add to the app. It stops with an error that names the address, and changes nothing, when no account has that address or the account already has a factor.

### What changes with the setting on

With `DEMO_ALLAUTH_SIGN_IN=true`, the demo also sets `RESTSTROKE_DECIDING_CHECK` to `accounts.sign_in.may_decide`: the variant for django-allauth of the how-to "Choose the sign-in ways that may decide" in the reststroke docs. Only a sign-in with a password and a code of the second factor may decide a call, in the inbox and in the admin, a superuser included.

- An account that has no factor, for example an account of `createsuperuser` before its step, still signs in with its password. It keeps the access that it has, the admin included, but a decision is refused: the call stays as it was, the page says that this sign-in way may not decide, and the audit entry has the code `sign_in_way_not_allowed`. Give the account its factor (above), sign in again with the code, and it decides.
- A person who is not staff gets no admin page: the admin sends them to the admin login, which answers 403 (Forbidden) with no form. With the setting off, the admin login shows its form and says that the account may not open the page.
- `seed_demo` loads the same data and history as with the setting off. It turns the rule off only while it writes the history, because that history decides with no request; the rule is back as soon as the history is written, also on an error.
- The demo has no provider sign-in, so the provider branch of the function is proved by a test of its records, not by a sign-in.
- The demo shows the practice, not its protection: the password `demo` and the keys are public.

With the setting off (the default), no setting names the sign-in ways and every sign-in decides, as before.

## Real mode

To run the real mode in Docker, add the override file `compose.real.yaml`. The two LangGraph agents then reach the model provider, through an egress proxy, and nothing else outside Docker. The proxy (`demo/egress_proxy`) tunnels a `CONNECT` only to the targets of its allow list (`ALLOWED` in `demo/egress_proxy/proxy.py`, now `api.anthropic.com:443`) and answers 403 to any other host, port or method. Each agent reaches it on its own internal network, so the agents still share no network, and only the proxy is on the network that leaves Docker. Plain `docker compose up` does not read the override, so the agents have no route out. The override needs a key file, also for the checks, but a file with a made-up value is enough: the checks make no request to the provider.

```sh
printf '%s\n' not-a-real-key > /tmp/anthropic.key
chmod 644 /tmp/anthropic.key
export ANTHROPIC_KEY_FILE=/tmp/anthropic.key
docker compose -f compose.yaml -f compose.real.yaml up -d --wait
COMPOSE_FILE=compose.yaml:compose.real.yaml scripts/demo_check.sh
```

Output: `ok` lines for the two agents and for the proxy (it tunnels `api.anthropic.com:443` and refuses `example.com:443`, `api.anthropic.com:80` and `api.anthropic.com.example.net:443`), and no `FAIL` line (the CI job "Demo real mode" runs them, with a file of a made-up value in place of the key).

To run the two LangGraph agents with a real model, Claude Haiku (`claude-haiku-5-5`), give the override a key file. Each request is paid on your API credit, so:

- Create a key of its own in a workspace of the Anthropic console with a monthly spend limit, and use that key for the demo only. A reached limit ends a run with a log line, not a charge above it.
- Put the key alone in a file outside the repository, in a folder only you can open. The container user is `nobody`, so the file itself must be readable by others. `read -rs` keeps the key out of the shell history:

  ```sh
  mkdir -p ~/.config/reststroke-demo
  chmod 700 ~/.config/reststroke-demo
  read -rs key && printf '%s\n' "$key" > ~/.config/reststroke-demo/anthropic.key; unset key
  chmod 644 ~/.config/reststroke-demo/anthropic.key
  ```

- Start the demo with the path in `ANTHROPIC_KEY_FILE`. Without it, `docker compose` stops with an error that names the variable. Only the two LangGraph agents mount the key, as the secret `anthropic_key` (`/run/secrets/anthropic_key`); it is in no environment variable and no log line:

  ```sh
  export COMPOSE_FILE=compose.yaml:compose.real.yaml
  export ANTHROPIC_KEY_FILE=~/.config/reststroke-demo/anthropic.key
  docker compose up -d --wait
  docker compose exec -T web python manage.py seed_demo
  docker compose exec agent python -m langgraph_demo --agent assistant-support
  docker compose exec agent-relances python -m langgraph_demo --agent assistant-relances
  ```

  The model comes from `DEMO_MODEL` in your shell (1 to 64 letters, digits and `.`, `_`, `:`, `-`): `DEMO_MODEL=<another model> docker compose up -d`.
- A missing or unreadable key file, a key that Anthropic refuses, a reached spend limit and an Anthropic that does not answer each end the run with one French log line that names the cause (a model name that Anthropic does not know, too many requests, a billing problem and any other error of Anthropic, with its status, are four more), and the exit code 1.

The conversation and the results of the tools go to Anthropic: keep the data of the demo fictitious, and never load a real customer into it.

## The containers

![Diagram of the containers of the demo with compose.yaml and compose.real.yaml: each service, each network with its members and whether it is internal, each published port on 127.0.0.1 (the web app on 8000, the database on 5432; the gate and the tools publish none), the secret that each service mounts (only the gate and the tools mount billing_key; only the two agents mount anthropic_key), the calls between them with what goes on each and its key (the agents reach only the gate and the egress proxy, never a tool, the web app, the scheduler or the database), and the one link that leaves the host, from the egress proxy to the model provider)](../doc/diagrams/demo-containers.drawio.png)

The diagram shows the demo with `compose.yaml` and the override file `compose.real.yaml` (dashed orange: the real mode only), not the sign-in overlay. An arrow is a call that the demo makes, not a `depends_on`.

- The key of the tools is the file `docker/demo/billing.key`, the key of the gate is the file `docker/demo/gate.key`, and the handle secret of the gate is the file `docker/demo/handle.secret`. They are committed and they are not secrets: the point is that only the gate and the tools mount the key of the tools, and only the gate mounts its own key (the web app has only its hash, which the demo settings hold) and its handle secret. The files must be readable by all (mode 644), because the gate and the tools run as `nobody`.
- `seed_demo` gives the demo agent the key `demo-agent-key-not-a-secret`, which the scripted agent sends; this key is in the repository and is not a secret.
- The tools and the gate publish no port. The tools that send a message (`send_message`) or a reminder (`send_reminder`) send nothing: each writes a log line.
- The agent shares a network only with the gate, and `scripts/demo_check.sh` checks that it reaches the gate and not the tools, the web app or the database.
- The `scheduler` service runs `expire_calls` every minute, so a call past its deadline ends with "no".
- The demo sets `SECURE_CSP` in `demo/config/settings.py`, on Django 6.0 and later (on 5.2 it sends no policy): `default-src`, `img-src` and `form-action` are `'self'`, `script-src` and `style-src` are `'self'` and a nonce (for the admin), `object-src`, `base-uri` and `frame-ancestors` are `'none'`.

## Stop and reset

```sh
docker compose down
```

Add `-v` to also delete the data. `seed_demo` again puts the demo data back to its first state.

## Tests of the demo

The tests of the demo run with the tests of reststroke: see [section 7 of `CONTRIBUTING.md`](../CONTRIBUTING.md#7-run-the-tests-and-checks).
