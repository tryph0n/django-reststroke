# django-reststroke

*Agent actions rest until a human lets them play.*

Human approval for AI agent actions in Django: proposed by the agent, approved next to the record, executed with the requester's own permissions, fully audited.

Named after the rest stroke, the gypsy jazz picking technique Django Reinhardt used: the pick comes to rest on the next string before the note moves on.

**Status:** in development. Not ready for use.

## Development

This section is for the developers of the project. You run the code and the tests on your machine, outside Docker, as the CI does, so that a local result matches the CI. Docker runs only the database and the checks that need a system tool.

A pull request that changes how to install, run or check the project also updates this guide.

### 1. Prerequisites

- git, with `user.name` and `user.email` set (git refuses a commit without them; `git config user.email` prints yours), and bash: the checks are bash scripts.
- [uv](https://docs.astral.sh/uv/getting-started/installation/) 0.13.x: the uv commands of the project refuse another version (`required-version` in `pyproject.toml`). `uv --version` prints `uv 0.13.<n>`. The CI uses the version of `UV_VERSION` in `.github/workflows/ci.yml`; to get it with a standalone install: `uv self update <version>`. You need no Python: uv installs it (step 3).
- [Docker Engine](https://docs.docker.com/engine/install/) 28.0 or later, with the Compose and Buildx plugins (Docker Desktop has them). `docker version --format '{{.Server.Version}}'` prints 28.0 or later, without sudo: the steps and the checks run `docker` as your user. On Linux, if it needs sudo, follow [Manage Docker as a non-root user](https://docs.docker.com/engine/install/linux-postinstall/#manage-docker-as-a-non-root-user). Before 28.0, the other machines of the local network can reach the database (header of `compose.yaml`). Docker also runs the translation check in the toolchain image (`docker/toolchain/Dockerfile`), so the machine needs no GNU gettext.
- The other tools of the checks come from `uv.lock`.
- While the repository is private: [gh](https://cli.github.com/) or an SSH key on GitHub, to clone it (step 2). Logged in, gh also gives a GitHub token to the workflow security check (step 9).

### 2. Get the code

While the repository is private, your GitHub account needs read access to it, and git must log in to GitHub, which refuses a password. Run `gh auth login` first, choose HTTPS, and answer yes to `Authenticate Git with your GitHub credentials?`. Or clone with the SSH URL, `git@github.com:tryph0n/django-reststroke.git`, if your SSH key is on GitHub.

```sh
git clone https://github.com/tryph0n/django-reststroke.git
cd django-reststroke
```

git prints `Cloning into 'django-reststroke'...`.

### 3. Install the dependencies

```sh
uv sync --locked --all-extras
```

uv installs the Python of `.python-version` if it is missing, and creates `.venv`. Then it installs exactly the versions of `uv.lock`, with all the extras and the development tools, as the CI does. It prints `Installed <n> packages in <time>`, then one `+ <package>==<version>` line for each package.

### 4. Create `.env`

```sh
cp .env.example .env
```

`.env` is git-ignored. Its values are for local development only: debug mode is on. `.env.example` explains each variable.

### 5. Start the database

```sh
docker compose up -d --wait db
```

The command returns when PostgreSQL is ready, with the line `Container django-reststroke-db-1 Healthy`. The database listens on `127.0.0.1:5432`: this machine reaches it, and no other machine does. Port 5432 must be free.

### 6. Apply the migrations and load the demo data

```sh
uv run --env-file .env python demo/manage.py migrate
uv run --env-file .env python demo/manage.py seed_demo
```

Each migration prints `Applying <app>.<migration>... OK`. A second run prints `No migrations to apply.`

`seed_demo` prints `Démo prête : 4 utilisateurs (mot de passe : demo), 4 clients et 6 factures.` It creates the demo users alice, bob, carol and dave, their groups, the customers A to D and their invoices. A second run creates no duplicate. It resets the password, the groups, the status (active, not staff, not superuser) and the permissions of each demo user, the permissions of the groups (none for now), the account managers and the invoices. In the web container of `compose.yaml`: `docker compose exec web python manage.py seed_demo`.

### 7. Run the demo

```sh
uv run --env-file .env python demo/manage.py runserver
```

The server prints `Starting WSGI development server at http://127.0.0.1:8000/`, and http://127.0.0.1:8000/admin/ shows the login page of the admin, in French. Ctrl+C stops the server. To log in, first create a user: `uv run --env-file .env python demo/manage.py createsuperuser`.

The tasks of the demo run in the task worker. Start it in a second terminal:

```sh
uv run --env-file .env python demo/manage.py db_worker
```

The worker prints `Starting worker worker_id=<id> queues=default`. Ctrl+C stops it.

### 8. Run the tests and the checks

```sh
uv run --env-file .env pytest
uv run --locked prek run --all-files
```

pytest ends with `<n> passed`. prek runs each check of `.pre-commit-config.yaml` on all the files, except the commit message check, which runs on `git commit` (step 9), and prints `Passed` for each one. The translation check needs Docker, and its first run also builds the toolchain image, so it takes longer. When a check fails, its message tells what to do. A new migration also needs `uv run ruff format` once, because Django writes it in a style that ruff format changes. The header of `scripts/translations.sh` gives the steps to update the French catalog.

`doc/adr/` holds the architecture decisions. An ADR that has a spike gives the command that runs the spike again.

### 9. Install the local hooks

```sh
uv run --locked prek install
```

prek prints `` Installed Git hook at `.git/hooks/pre-commit` ``, then the same line for `pre-merge-commit` and `commit-msg`. Then each commit runs the checks of the files that it changes, and the `commit-msg` hook refuses a message that does not follow [Conventional Commits 1.0.0](https://www.conventionalcommits.org/en/v1.0.0/). `git commit --no-verify` skips the checks, so the CI stays the guarantee.

If you have a GitHub token, the workflow security check (zizmor) uses it for its online audits: log in with `gh auth login`, or set `GH_TOKEN`. The header of `.pre-commit-config.yaml` gives the details.

To stop the database: `docker compose stop db`. `docker compose down -v` also deletes its data.
