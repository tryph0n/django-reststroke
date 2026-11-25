# django-reststroke

*Agent actions rest until a human lets them play.*

Human approval for AI agent actions in Django: proposed by the agent, approved next to the record, executed with the requester's own permissions, fully audited.

Named after the rest stroke, the gypsy jazz picking technique Django Reinhardt used: the pick comes to rest on the next string before the note moves on.

**Status:** in development. Not ready for use.

## Development

A pull request that changes how to install, run or check the project also updates this guide.

### 1. Prerequisites

- git, with `user.name` and `user.email` set (`git config user.email`), and bash.
- [uv](https://docs.astral.sh/uv/getting-started/installation/) 0.13.x, required: `uv --version` → `uv 0.13.<n>`. CI version: `UV_VERSION` in `.github/workflows/ci.yml` (standalone install: `uv self update <version>`).
- [Docker Engine](https://docs.docker.com/engine/install/) 28.0 or later, with Compose and Buildx, [without sudo](https://docs.docker.com/engine/install/linux-postinstall/#manage-docker-as-a-non-root-user): `docker version --format '{{.Server.Version}}'`. Before 28.0, the local network can reach the database (`compose.yaml`).
- [gh](https://cli.github.com/) or an SSH key on GitHub.

### 2. Get the code

Private repository: you need read access. GitHub refuses a git password, so:

- HTTPS: run `gh auth login`, choose HTTPS, answer yes to `Authenticate Git with your GitHub credentials?`.
- SSH: clone `git@github.com:tryph0n/django-reststroke.git` instead.

```sh
git clone https://github.com/tryph0n/django-reststroke.git
cd django-reststroke
```

Output: `Cloning into 'django-reststroke'...`

### 3. Install the dependencies

```sh
uv sync --locked --all-extras
```

Output: `Installed <n> packages in <time>`, then `+ <package>==<version>` lines.

### 4. Create `.env`

```sh
cp .env.example .env
```

Local development only (debug mode on). `.env.example` explains the variables.

### 5. Start the database

```sh
docker compose up -d --wait db
```

Output: `Container django-reststroke-db-1 Healthy`. Port 5432 must be free. Stop: `docker compose stop db` (`docker compose down -v` also deletes the data).

### 6. Migrate and load the demo data

```sh
uv run --env-file .env python demo/manage.py migrate
uv run --env-file .env python demo/manage.py seed_demo
```

Output: `Applying <app>.<migration>... OK` (`No migrations to apply.` on a second run), then `Démo prête : 4 utilisateurs (mot de passe : demo), 4 clients et 6 factures.` Run `seed_demo` again to reset the demo data (users alice, bob, carol, dave).

### 7. Run the demo

```sh
uv run --env-file .env python demo/manage.py runserver
```

Output: `Starting WSGI development server at http://127.0.0.1:8000/`. Admin: http://127.0.0.1:8000/admin/. To log in, first run `uv run --env-file .env python demo/manage.py createsuperuser`.

In a second terminal, start the task worker:

```sh
uv run --env-file .env python demo/manage.py db_worker
```

Output: `Starting worker worker_id=<id> queues=default`

To run the gate, the process that holds the tool keys, write a config file and start it:

```sh
uv run python -m reststroke.gate gate.toml
```

Output: `gate listening on http://127.0.0.1:8100/mcp`. Config format: header of `src/reststroke/gate/config.py`. The demo tool servers come with #130.

### 8. Run the tests and checks

```sh
uv run --env-file .env pytest
uv run --locked prek run --all-files
```

Output: `<n> passed`, then `Passed` per check.

- The first run is slower: it builds a Docker image.
- After a new migration, run `uv run ruff format` once.
- French catalog: header of `scripts/translations.sh`. Architecture decisions: `doc/adr/`.

### 9. Install the local hooks

```sh
uv run --locked prek install
```

Output: `` Installed Git hook at `.git/hooks/pre-commit` ``, then the same for `pre-merge-commit` and `commit-msg`. Each `git commit` then checks the changed files and the message ([Conventional Commits 1.0.0](https://www.conventionalcommits.org/en/v1.0.0/)). `git commit --no-verify` skips the checks: the CI stays the guarantee.

zizmor runs its online audits only with a GitHub token (`gh auth login` or `GH_TOKEN`). Details: header of `.pre-commit-config.yaml`.
