# Developer guide

A pull request that changes how to install, run or check the project also updates this guide and the pages of the documentation site that describe it: the tutorial (`doc/getting-started/tutorial.md`), the install steps (`doc/getting-started/install.md`), the gate how-to (`doc/how-to/gate-and-agent.md`) and the settings (`doc/reference/settings.md`).

A pull request that adds or removes a part, a route between parts or a key holder, or that adds a new key of a part, also updates the diagrams of the path of a tool call: `doc/diagrams/call-path-readme.drawio.png` (`README.md`, section "How a tool call passes"), `doc/diagrams/call-path-activity.drawio.png` (`doc/explanation/how-it-works.md`) and `doc/diagrams/call-path-sequence.drawio.png` (ADR-004, section "Decision"). A pull request that adds or removes a service, a network, a published port or a secret in a Compose file of the demo (`compose.yaml`, `compose.real.yaml`) also updates `doc/diagrams/demo-containers.drawio.png` (`doc/getting-started/tutorial.md`, section "Notes on the demo"), because a diagram that no rule keeps up to date goes false at the next change of the demo. A pull request that changes the steps of "The workflow" in `README.md` updates `doc/diagrams/workflow.drawio.png`. Each diagram is a pair in `doc/diagrams/`: the text source `<name>.drawio` (one element per line, so that a pull request shows the changed cells) and the PNG `<name>.drawio.png` exported from it. To change a diagram, edit the source (in draw.io, or as text), run `scripts/diagrams.sh` (or `scripts/diagrams.sh <name>`), and commit both files. The export needs draw.io desktop 30.2.4 or later (older versions write the copy of the diagram in a form that strict PNG readers refuse, or cannot read it back) and a display, or `xvfb-run` when `DISPLAY` is not set; the script unsets `DBUS_SESSION_BUS_ADDRESS`, which hangs the export on WSL2. `scripts/check_diagrams.py` checks, with no draw.io, that each PNG holds the text of its source; prek runs it on each commit that changes a file of `doc/diagrams/`, and the job "Lint and build" runs it too.

## 1. Prerequisites

- git, with `user.name` and `user.email` set (`git config user.email`), and bash.
- [uv](https://docs.astral.sh/uv/getting-started/installation/) 0.13.x, required: `uv --version` → `uv 0.13.<n>`. CI version: `.github/uv-version.txt` (standalone install: `uv self update <version>`).
- [Docker Engine](https://docs.docker.com/engine/install/) 28.0 or later, with Compose and Buildx, [without sudo](https://docs.docker.com/engine/install/linux-postinstall/#manage-docker-as-a-non-root-user): `docker version --format '{{.Server.Version}}'`. Before 28.0, the local network can reach the database (`compose.yaml`).
- [gh](https://cli.github.com/) or an SSH key on GitHub.

A login is not needed to clone or to run the steps below. It is needed for three actions: a push of a branch (for a pull request), `gh workflow run` (section 10), and the online audits of zizmor (section 10). GitHub refuses a git password, so log in in one of these ways:

- HTTPS: run `gh auth login`, choose HTTPS, answer yes to `Authenticate Git with your GitHub credentials?`.
- SSH: add an SSH key to your GitHub account, and use the remote `git@github.com:tryph0n/django-reststroke.git`.

## 2. Get the code

The repository is public: a clone needs no login.

```sh
git clone https://github.com/tryph0n/django-reststroke.git
cd django-reststroke
```

Output: `Cloning into 'django-reststroke'...`

## 3. Install the dependencies

```sh
uv sync --locked --all-extras
```

Output: `Installed <n> packages in <time>`, then `+ <package>==<version>` lines.

This installs the package, the extra `gate` and the group `dev` (which holds `demo`, `lint` and the test tool Hypothesis). It removes from `.venv` the packages of the other groups (`docs`, `release`, `hooks`, `spikes`, `example`). `uv sync` is exact: it removes each package that it does not select. It keeps prek, which the installed git hooks call, because prek is in `dev`; the group `hooks` holds only `actionlint-py` and `shellcheck-py`. A command that needs one of these groups installs it again with `uv run --locked --only-group <group>` (`uv run --locked --group spikes` for the spikes, `uv run --locked --extra gate --group example` for the LangGraph example, which also needs `fastmcp` from the extra `gate`), because `uv run` adds packages and removes none. The commands of sections 8 and 10 and the local hooks (`.pre-commit-config.yaml`) already do so.

## 4. Create `.env`

```sh
cp .env.example .env
```

Local development only (debug mode on). `.env.example` explains the variables.

## 5. Start the database

```sh
docker compose up -d --wait db
```

Output: `Container django-reststroke-db-1 Healthy`. Port 5432 must be free. Stop: `docker compose stop db` (`docker compose down -v` also deletes the data).

## 6. Migrate and load the demo data

```sh
uv run --locked --env-file .env python demo/manage.py migrate
uv run --locked --env-file .env python demo/manage.py seed_demo
```

Output: `Applying <app>.<migration>... OK` (`No migrations to apply.` on a second run), then `Démo prête : 4 utilisateurs (mot de passe : demo), 4 clients, 10 factures, les agents assistant-support et assistant-relances, 6 outils et 10 règles. Historique : 9 appels.` (`Historique déjà présent : rien n'est ajouté.` on a second run)

Run `seed_demo` again to reset the demo data: the users `alice@entreprise.example`, `bob@entreprise.example`, `carol@entreprise.example` and `dave@entreprise.example`, the customers (with their billing address), the invoices (four of them late and open), the reminders already sent, the agents `assistant-support` and `assistant-relances` (their purpose, their contact group and their list of requesters, the groups `support` and `billing_managers`), the kinds of work of the tools (three kinds; `send_message` has none), the rights of the agents to the six tools, the rights of the groups and the rules. `assistant-support` has a right to each of the six tools; `assistant-relances` has none to `read_invoice_note`. The tool `send_reminder` sends the reminder of one late open invoice (it sends nothing and writes a log line, and records the reminder): it refuses a call whose address or reminder count is not the one in the database, and three rules cover it, an "accept" rule with a budget of 20 calls a day and two "ask" rules (an address that no person checked, a second reminder of an invoice within 7 days). The tool `list_late_invoices` gives the open invoices that are past due, with the address of the customer and the number of reminders sent in the last 7 days, only for the customers that the requester can see; the reminders and the addresses go back to those of the demo data at each run. The group `it_service`, the contact of `assistant-relances`, has no member, no permission and no right, and is in no requester list: a contact is for display only. The calls and the credit notes stay. The "accept" rules of `list_customer_names` and `send_reminder` are created again, so their budget of 20 calls a day starts again.

The first load also writes a history of 9 calls from `alice@entreprise.example` and `carol@entreprise.example`, in the session `demo-history`, so that the inbox and the admin pages show calls at once: reads that a rule accepts, a read of the names that a rule refuses, a credit note of 15.00 that a rule accepts (the rule on `issue_credit_note` accepts the amounts between 0.01 and 20.00), a credit note that `dave@entreprise.example` refuses, one that `dave@entreprise.example` accepts, and a credit note and a message that wait. The ninth call is from `assistant-relances` for `alice@entreprise.example`: a read of the note of F-2026-001, a tool with an "accept" rule that the agent has no right to use, so it waits (`agent_without_right`) and its decision page shows the wait text and the alert "Hors de la liste d’outils de l’agent". After the calls, `bob@entreprise.example` writes the text of the rule that accepts note reads again and `dave@entreprise.example` activates it, so that the rule has a second version and the audit has one activation. The calls come through the services of reststroke (the arrival and the decision), with their fingerprints and audit entries. A call that is accepted stays "accepted": the gate asks the forward just before it runs a tool, and the load does not. A new load adds no second history, and it cannot remove the first, because audit entries refuse a deletion: to start from an empty history, delete the database with `docker compose down -v` (section 5). The history is dated from the first load. The rule on `send_message` (comparison "ends with", does not match `@entreprise.example`) is in observation: it records what it would refuse in the audit and leaves the decision to a person.

A demo database made before the email became the sign-in field: `migrate` keeps each account, which then signs in with its address (`<first name>@entreprise.example`, password `demo`) and no longer with its user name. It stops, and changes nothing, when two accounts have the same email in any case, or when an account has an empty email or an email of spaces only (the database now refuses it); the message names the accounts and gives the way out, an empty database: `docker compose down -v`, then start the demo again (a call, a decision and an audit entry protect their person, so the accounts cannot be merged by hand and no email is made up).

## 7. Run the demo

```sh
uv run --locked --env-file .env python demo/manage.py runserver
```

Output: `Starting WSGI development server at http://127.0.0.1:8000/`. Admin: http://127.0.0.1:8000/admin/. Sign-in page: http://127.0.0.1:8000/accounts/login/. Sign in as any of `alice@entreprise.example`, `bob@entreprise.example`, `carol@entreprise.example` or `dave@entreprise.example` (password `demo`) and you reach the inbox. `bob@entreprise.example` and `dave@entreprise.example` also have access to the admin: they decide the calls, read the calls with their audit entries, and write the rules of the demo tools. A rule written by one waits until the other activates it (`bob@entreprise.example` wrote the rule that waits). `alice@entreprise.example` and `carol@entreprise.example` have no access to the admin, and the admin login is for the staff users only. To log in as a superuser, first run `uv run --locked --env-file .env python demo/manage.py createsuperuser`: it asks for the email address (the sign-in value, stored in lower case; the user name is gone) and a password. The sign-in page and the admin login take the address in any case. With `DEMO_ALLAUTH_SIGN_IN=true`, give that account its second factor with the step of [`demo/README.md`](demo/README.md), or its password alone cannot decide.

When a call starts to wait, the demo sends an email to each person who may decide it (here `bob@entreprise.example` and `dave@entreprise.example`, whose addresses are `<name>@entreprise.example`). The demo uses the console backend: the email appears in the terminal of `runserver` (in Docker, `docker compose logs web`). It holds the tool, the deadline in Paris time and the link to the decision page (`DEMO_SITE_URL` in `demo/config/settings.py`), and no argument value. When no person with a right may decide the call, only a superuser may, and the notice goes to `DEMO_NOTICE_RECIPIENTS` instead. The same people get a second email, a reminder, when half of the waiting time of the call has passed (12 hours with the default deadline of one day): `expire_calls` sends the signal `call_deadline_near` and the demo turns it into this email, with the same link and deadline, and the same notice recipients when no person may decide. This email appears where `expire_calls` runs: in Docker, `docker compose logs scheduler`; outside Docker, in the output of the command or of its cron line. A call that nobody decides before its deadline gets a third email, in the same place: `expire_calls` expires it and sends the signal `call_refused` with the code `deadline_passed`, and the demo tells the same people (no argument value, the link and the deadline). The other refusals send no email. The first load of the demo (`seed_demo`) sends no email for its history; its calls that still wait get the reminder 12 hours later. The receivers are in `demo/billing/notifications.py`; a host that wants the same wires its own receiver ([Tell the persons who decide when a call waits](https://django-reststroke.readthedocs.io/en/latest/how-to/host-advice.html)).

The other steps of the demo are on the documentation site: the demo in Docker, with the gate, the tools, the scripted agent and the two LangGraph agents ([Tutorial: run the demo and decide a call](https://django-reststroke.readthedocs.io/en/latest/getting-started/tutorial.html)); the deadline of the calls and the cron line of `expire_calls` ([Install in your project](https://django-reststroke.readthedocs.io/en/latest/getting-started/install.html)); the key and the handle secret of the gate (the command `python -m reststroke.gate.new_handle_secret <file>` and the required setting `handle_secret_file`), its config and the agents ([Run the gate and add an agent](https://django-reststroke.readthedocs.io/en/latest/how-to/gate-and-agent.html)).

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
cd demo
uv run --locked python -m scripted_agent --sign-in --gate-url http://gate:8100/mcp --resolve gate=127.0.0.1 --wait-limit 0
```

The agent opens the sign-in page of Keycloak in your browser and waits on `http://localhost:8250/callback` (the one redirect URI that the realm accepts). Sign in as `alice@entreprise.example`, `bob@entreprise.example`, `carol@entreprise.example` or `dave@entreprise.example` with the password `demo`: the agent then plays the script and prints the four lines of the replay. When no browser opens, the terminal shows the line `Page de connexion (...) : http://127.0.0.1:8080/...` on one line: copy that address and open it by hand. The library prints the same URL on several wrapped lines (`OAuth authorization URL: ...`): ignore that one. The calls are stored with the user that signed in as their requester. When the agent signed in as `alice@entreprise.example`, sign in to the inbox as `bob@entreprise.example`, who may decide the calls (http://127.0.0.1:8000/accounts/login/): the list shows "prouvé par une connexion" ("proven by a sign-in"; the demo is in French only) under the requester of each waiting call. Each run signs in again, as the client library keeps the tokens in memory. `eve@entreprise.example` can sign in at Keycloak too, but has no account in reststroke and gets `no` for each call.

With WSL2 and a browser on Windows, the agent and its callback run in WSL2. Windows forwards `localhost` to WSL2 by default, so the browser should reach `http://localhost:8250/callback`; this is not checked yet. If the page does not come back, check the networking mode of WSL2 (`.wslconfig`) or copy the address of the failed redirect and open it with curl in WSL2.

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

## 8. Run the tests and checks

```sh
uv run --locked --env-file .env pytest
uv run --locked --env-file .env pytest demo/tests
uv run --locked prek run --all-files
```

Output: `<n> passed` for each of the two test runs, then `Passed` per check. The first run tests reststroke (`tests/`) on its own settings and its own user model (`tests/testproject/`), which do not use the demo. The second runs the tests of the demo (`demo/tests/`) on the settings of the demo: one pytest process configures Django once, so the two runs are separate, each with its own configuration (`demo/tests/pytest.toml` for the demo). The CI runs both in each cell of its test matrix.

- The first run is slower: it builds a Docker image.
- After a new migration, run `uv run --locked ruff format` once.
- The system checks of Django run on the test project with `uv run --locked --no-env-file django-admin check --fail-level WARNING --pythonpath tests --settings testproject.settings`. Prek, each cell of the test matrix and the run "Newest versions" start it. A warning fails it, and it needs no database server. It is plain `check`, not `--deploy`: the test project has no production settings.
- The tests of the LangGraph example (`tests/test_langgraph_example.py` and `tests/test_langgraph_wait.py`, code in `examples/langgraph_agent/`) skip themselves when the group `example` is not installed, because `uv sync --locked --all-extras` removes it. Run them with `uv run --locked --all-extras --group example --env-file .env pytest tests/test_langgraph_example.py tests/test_langgraph_wait.py`. The CI installs the group, so the tests run there on each Python version and in the lowest-direct job. The example runs with no model key: a scripted model plays four calls to the tool server of the example. To run it against your own gate, follow [Connect a LangGraph agent to the gate](https://django-reststroke.readthedocs.io/en/latest/how-to/langgraph-agent.html), step 6.
- The two LangGraph agents of the demo (`demo/langgraph_demo/`) use the graph of the example, each with its own scripted model. Their tests, `demo/tests/test_langgraph_demo.py`, need the group `example` too: `uv run --locked --all-extras --group example --env-file .env pytest demo/tests/test_langgraph_demo.py`. The agents run in the Docker demo with a command each: `docker compose exec agent python -m langgraph_demo --agent assistant-support` and `docker compose exec agent-relances python -m langgraph_demo --agent assistant-relances` (after `seed_demo`; the second logs a line for each reminder, and two reminders wait for a person).
- The sign-in mode against a Keycloak over HTTPS, as a host runs it (`docker/idp-https/`): `docker/idp-https/check.sh`. It needs Docker with Compose (28.0 or later), `curl`, `jq`, `openssl` and `uv`, and it pulls the images of Keycloak and nginx (about 750 MB the first time). It starts Keycloak with a test certificate authority and the gate behind an nginx proxy with TLS, runs six cases (the listed client 200, the other client 401, no token 401 with the pointer to the metadata, the metadata over `https`, no `plain_http` warning, no trust of the test authority 401), prints `All 6 cases passed.`, then removes its containers, network and files, also when a case fails. It takes about 1 minute once the images are there. It uses the ports 8443 (Keycloak), 9443 (the proxy) and 18100 (the gate) on 127.0.0.1; change them with `IDP_HTTPS_PORT`, `GATE_PROXY_PORT` and `GATE_PORT`, and the Compose project with `COMPOSE_PROJECT_NAME`. `docker/idp-https/up.sh` and `down.sh` start and stop Keycloak alone, and `token.sh agent-program` prints a token. CI runs it as the job "Sign-in mode over HTTPS".
- Property tests: `tests/test_call_sequences.py` draws sequences of steps (arrival, acceptance, refusal, change, forward, expiry) with Hypothesis, and checks the guarantees of a call after each step. Its examples are fixed (`derandomize=True`), so a run gives the same result each time. To search other sequences, remove `derandomize=True` from `PROPERTY_TESTS` in your copy; when a sequence fails, Hypothesis prints the shortest one.
- The tests of the audit role (`tests/test_audit_role_runs.py`) create a role in the cluster and switch to it: the database user of the tests must be a superuser, as the users of the demo database and of the CI are (the `postgres` image makes `POSTGRES_USER` a superuser).
- A test makes its persons through the shared helpers of `tests/tools.py` (`person()`, `staff()`, `superuser()`), not with `create_user()`, `create_superuser()` or `get_or_create()` of the user model. The demo tests have their own copy of these helpers (`demo/tests/demo_users.py`), because they leave this repository with the demo: a change of a helper in `tests/` does not reach its copy. A test of a way to make a person (a form, a command, a refusal of the database) may call the user model, because a helper would hide the call that it tests.
- Documentation site: `uv run --locked --only-group docs sphinx-build -W --keep-going doc doc/_build`, then open `doc/_build/index.html`. The build needs no Django and no extra. Read the Docs builds the same site from `.readthedocs.yaml`. The home page includes the whole `README.md`, which PyPI also shows: put a section for users there, and a section for contributors in this guide. Each docstring in `src/reststroke` follows the Google style (`Args:`, `Returns:`, `Raises:`); `ruff check` enforces it.
- The newest versions: a host installs the newest versions that the bounds of `pyproject.toml` allow, not `uv.lock`. Before each release, start the run "Newest versions" (step 2 of section 10, "Publish a version"). It installs with `uv sync --upgrade --all-extras --group example`, lists the versions in the run summary, and runs the checks and the tests on Python 3.12 and 3.15. The release waits until both jobs pass. The button "Run workflow" in the Actions tab starts it too. The same commands run locally, in a copy of the checkout, because `--upgrade` rewrites `uv.lock`: `uv sync --upgrade --all-extras --group example`, then `uv pip freeze`.
- A change of the test matrix needs the same change in the required checks of the ruleset of `main`, which only the owner of the repository edits, because a required check that no job reports blocks each pull request. The cells "Django latest" of the CI install the newest Django that the bound allows, pre-releases included (6.1 until the first 6.2 pre-release), on PostgreSQL 16. Until Django 6.2 final, a red cell does not block a merge. The FastMCP bound stays on the minor that the CI tests (`<4.3`): move it only in a release, after the tests pass on the new minor.
- French catalog: header of `scripts/translations.sh`. Each French text of the catalog uses the typographic apostrophe `’` (U+2019), never the straight `'`, so the pages show one kind; `tests/test_catalog_apostrophe.py` checks it. Architecture decisions: `doc/adr/`.

## 9. Install the local hooks

```sh
uv run --locked prek install
```

Output: `` Installed Git hook at `.git/hooks/pre-commit` ``, then the same for `pre-merge-commit` and `commit-msg`. Each `git commit` then checks the changed files and the message ([Conventional Commits 1.0.0](https://www.conventionalcommits.org/en/v1.0.0/)). `git commit --no-verify` skips the checks: the CI stays the guarantee. On each pull request, the workflow "PR" checks that the title follows Conventional Commits 1.0.0 with the types `build`, `chore`, `ci`, `docs`, `feat`, `fix`, `perf`, `refactor`, `revert`, `style` and `test`, and that the description has a line `Closes #N` of its own.

zizmor runs its online audits only with a GitHub token (`gh auth login` or `GH_TOKEN`). Details: header of `.pre-commit-config.yaml`.

The release steps, including the online audits of zizmor, are in section 10.

## 10. Publish a version

The owner of the repository runs the steps marked "(owner)", because they publish the package.

1. The release pull request, with the title `chore: release v<version>` (the check "PR" accepts a description with no `Closes #N` line only for this title). It names the passing run of "Newest versions" on its branch (step 2) and the result of the online audit of zizmor (step 3), because the release waits until both pass. It sets the version in `pyproject.toml` and in `uv.lock` (run `uv lock`: `uv.lock` holds the version of the project, and a change of `pyproject.toml` alone fails the hook `uv-lock` and the step `uv sync --locked` of the CI), and holds the section of the new version of `CHANGELOG.md`, generated from the commits on `main` (git-cliff, locked in the `release` group, settings in `cliff.toml`). Other PRs do not edit `CHANGELOG.md`:

   ```sh
   uv run --locked --only-group release git-cliff --unreleased --tag v<version> --prepend CHANGELOG.md
   ```

   Output: the new section goes under the heading of `CHANGELOG.md`; the older sections do not change. Each line is the title of one PR with the full URL of that PR, because GitHub does not link `#N` in a file. Only `feat`, `fix`, `perf`, `revert` and each breaking change (`!`) give a line, and the scope `demo` gives none. The command reads the title that each PR had at the merge. Edit the section by hand if needed (for example, remove the line of a PR that a later PR replaced). To preview the section without a change to the file, leave out `--prepend CHANGELOG.md`.
2. The run "Newest versions" on the branch of the release pull request, because the pull request names a run of the commit that it releases:

   ```sh
   gh workflow run newest.yml --ref <branch>
   ```

   The release waits until both jobs pass (see section 8).
3. zizmor with its online audits (it needs a GitHub token, see section 9):

   ```sh
   GH_TOKEN="$(gh auth token)" uv run --locked --only-group lint zizmor --persona pedantic .
   ```

   The release waits until zizmor reports no known flaw in an action: Dependabot alerts do not watch the actions pinned by SHA. Reasons and the base images left out: `doc/adr/005-actions-and-base-images.md`.
4. The merge of the release pull request.
5. (owner) The GitHub Release, with the tag `v<version>` on the merge commit. Create it in one of two ways:
   - With the command, which gives the target as the full SHA of the merge commit:

     ```sh
     gh release create v<version> --target <full SHA of the merge commit> --title v<version> --notes-file <file>
     ```

   - On the web page of the repository (Releases, "Draft a new release"), with a tag that already points to the merge commit.

   The text of the release is the section of the version in `CHANGELOG.md`, with the edits of the review of the release pull request: copy it into `<file>` or into the description. Do not let the tool create the tag from a branch: a new tag goes on the newest commit of the branch, and if `main` moved after the merge, the checks of `release.yml` still pass (the commit is on `main`, and the version stays the same until the next release pull request), but PyPI gets a commit that the release pull request did not hold.

   The publication of the release starts `.github/workflows/release.yml`, which has two jobs:
   - Build job. It fails, and nothing is published, if the tag is not `v` followed by the version of `pyproject.toml`, if the commit of the tag is not on `main`, or if `pip-audit` finds a known vulnerability in the runtime dependencies or in an extra, at the versions of `uv.lock` (the development groups are not searched). Then it prints the SHA-256 of each built file in the run summary and passes the files to the publish job.
   - Publish job. It builds nothing: it publishes the files of the build job to PyPI, with attestations, by Trusted Publishing (no token), in the `pypi` environment.

   The Actions pins of `release.yml` (full commit SHA, tag in a comment) are updated by hand, as those of `ci.yml`.
6. (owner) The approval of the publish job in the `pypi` environment.
7. (owner) The compare of the SHA-256 of the files of the build job, in the run summary, with those that PyPI shows.
8. Optional, to find the cause of a failed build job: run the tag and `main` checks locally, from a full clone:

   ```sh
   git fetch origin main --tags
   git switch --detach v<version>
   scripts/check-release.sh v<version>
   ```

   Output: `ok: tag v<version> matches the version, and commit <sha> is on refs/remotes/origin/main.` With a wrong tag or a commit that is not on `main`, it prints `error: ...` and exits with 1.
9. The failure rules:
   - After PyPI received a file, or for a fault in the code, publish the next version number, because PyPI never accepts a file name twice.
   - After a transient failure before any file is sent, run the failed jobs again for the same tag (`gh run rerun <id> --failed`), because a re-run keeps the commit and the ref of the release.
   - To withdraw a version, yank it and never delete it, because a yank keeps the files for the hosts that pin them.
