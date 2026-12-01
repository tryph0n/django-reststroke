# django-reststroke

*Agent actions rest until a human lets them play.*

Accept or refuse each tool call of an AI agent before it goes out, by a rule or by a person, in Django, and audit every decision.

Named after the rest stroke, the gypsy jazz picking technique Django Reinhardt used: the pick comes to rest on the next string before the note moves on.

**Status:** in development. Not ready for use.

[![Documentation status](https://app.readthedocs.org/projects/django-reststroke/badge/?version=latest)](https://django-reststroke.readthedocs.io/) Documentation: <https://django-reststroke.readthedocs.io/>

## How a tool call passes

Only the gate holds the tool keys and reaches the tool servers. A check or a rule answers each call at once, or a person decides it before its deadline; past the deadline, the call gets no. reststroke checks the call and the rights again before the gate sends an accepted call to its tool.

![Activity diagram of the path of one tool call, with one lane for each part and the key that each part holds](https://raw.githubusercontent.com/tryph0n/django-reststroke/main/doc/diagrams/call-path-activity.drawio.png)

<!-- end of the user part -->

## Development

A pull request that changes how to install, run or check the project also updates this guide.

A pull request that adds or removes a part, a route between parts or a key holder also updates the diagrams of the path of a tool call: `doc/diagrams/call-path-activity.drawio.png` (this README) and `doc/diagrams/call-path-sequence.drawio.png` (ADR-004, section "Decision"). Each file holds its image and its editable source: open it in draw.io, edit it, and export it as PNG with the option to include a copy of the diagram. Use draw.io 30.2.4 or later: older versions write that copy in a form that strict PNG readers refuse, or cannot read it back.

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

Output: `Applying <app>.<migration>... OK` (`No migrations to apply.` on a second run), then `Démo prête : 4 utilisateurs (mot de passe : demo), 4 clients, 6 factures, l'agent assistant-support, 4 outils et 4 règles.`

Run `seed_demo` again to reset the demo data: the users alice, bob, carol and dave, the customers, the invoices, the agent `assistant-support` and its list of requesters (the groups `support` and `billing_managers`), its four tools, their rights and their rules. The calls and the credit notes stay. The "accept" rule of `list_customer_names` is created again, so its budget of 20 calls a day starts again.

### 7. Run the demo

```sh
uv run --env-file .env python demo/manage.py runserver
```

Output: `Starting WSGI development server at http://127.0.0.1:8000/`. Admin: http://127.0.0.1:8000/admin/. Log in as `bob` or `dave` (password `demo`): they decide the calls and write the rules of the demo tools. A rule written by one waits until the other activates it (bob wrote the rule that waits). alice and carol have no access to the admin. To log in as a superuser, first run `uv run --env-file .env python demo/manage.py createsuperuser`.

The other steps of the demo are on the documentation site: the demo in Docker, with the gate, the tools and the scripted agent ([Tutorial: run the demo and decide a call](https://django-reststroke.readthedocs.io/page/getting-started/tutorial.html)); the deadline of the calls and the cron line of `expire_calls` ([Install in your project](https://django-reststroke.readthedocs.io/page/getting-started/install.html)); the key of the gate, its config and the agents ([Run the gate and add an agent](https://django-reststroke.readthedocs.io/page/how-to/gate-and-agent.html)).

### 8. Run the tests and checks

```sh
uv run --env-file .env pytest
uv run --locked prek run --all-files
```

Output: `<n> passed`, then `Passed` per check.

- The first run is slower: it builds a Docker image.
- After a new migration, run `uv run ruff format` once.
- Documentation site: `uv run --locked --only-group docs sphinx-build -W --keep-going doc doc/_build`, then open `doc/_build/index.html`. The build needs no Django and no extra. Read the Docs builds the same site from `.readthedocs.yaml`. The home page includes this README up to the comment `<!-- end of the user part -->`: put a section for users above that line, and a section for contributors below it. Each docstring in `src/reststroke` follows the Google style (`Args:`, `Returns:`, `Raises:`); `ruff check` enforces it.
- The newest versions: a host installs the newest versions that the bounds of `pyproject.toml` allow, not `uv.lock`. Before each release, start the run "Newest versions": `gh workflow run newest.yml --ref main`, or the button "Run workflow" in the Actions tab. It installs with `uv sync --upgrade --all-extras`, lists the versions in the run summary, and runs the checks and the tests on Python 3.12 and 3.15. The release waits until both jobs pass. The same commands run locally, in a copy of the checkout, because `--upgrade` rewrites `uv.lock`: `uv sync --upgrade --all-extras`, then `uv pip freeze`.
- The cells "Django latest" of the CI install the newest Django that the bound allows, pre-releases included (6.1 until the first 6.2 pre-release), on PostgreSQL 16. Until Django 6.2 final, a red cell does not block a merge. The FastMCP bound stays on the minor that the CI tests (`<4.3`): move it only in a release, after the tests pass on the new minor.
- French catalog: header of `scripts/translations.sh`. Architecture decisions: `doc/adr/`.

### 9. Install the local hooks

```sh
uv run --locked prek install
```

Output: `` Installed Git hook at `.git/hooks/pre-commit` ``, then the same for `pre-merge-commit` and `commit-msg`. Each `git commit` then checks the changed files and the message ([Conventional Commits 1.0.0](https://www.conventionalcommits.org/en/v1.0.0/)). `git commit --no-verify` skips the checks: the CI stays the guarantee.

zizmor runs its online audits only with a GitHub token (`gh auth login` or `GH_TOKEN`). Details: header of `.pre-commit-config.yaml`.

Before each release, run zizmor with its online audits (it needs a GitHub token, see above):

```sh
GH_TOKEN="$(gh auth token)" uv run --locked --only-group lint zizmor --persona pedantic .
```

The release waits until zizmor reports no known flaw in an action: Dependabot alerts do not watch the actions pinned by SHA. Reasons and the base images left out: `doc/adr/005-actions-and-base-images.md`.

In the release PR, generate the section of the new version of `CHANGELOG.md` from the commits on `main` (git-cliff, locked in the `release` group, settings in `cliff.toml`). Other PRs do not edit `CHANGELOG.md`:

```sh
uv run --locked --only-group release git-cliff --unreleased --tag v<version> --prepend CHANGELOG.md
```

Output: the new section goes under the heading of `CHANGELOG.md`; the older sections do not change. Each line is the title of one PR with the full URL of that PR, because GitHub does not link `#N` in a file. Only `feat`, `fix`, `perf`, `revert` and each breaking change (`!`) give a line, and the scope `demo` gives none. The command reads the title that each PR had at the merge. Edit the section by hand if needed (for example, remove the line of a PR that a later PR replaced). To preview the section without a change to the file, leave out `--prepend CHANGELOG.md`.

To publish the version, the maintainer sets the version in `pyproject.toml` in the release PR, merges it, then publishes a GitHub Release whose tag is `v<version>` on the merge commit. The publication of a Release starts `.github/workflows/release.yml`, which has two jobs:

- Build job. It fails, and nothing is published, if the tag is not `v` followed by the version of `pyproject.toml`, if the commit of the tag is not on `main`, if `twine check --strict` fails, or if `pip-audit` finds a known vulnerability in the runtime dependencies or in an extra, at the versions of `uv.lock` (the development groups are not searched). Then it prints the SHA-256 of each built file in the run summary, to compare with the files on PyPI, and passes the files to the publish job.
- Publish job. It builds nothing: it publishes the files of the build job to PyPI, with attestations, by Trusted Publishing (no token), in the `pypi` environment.

To run the tag and `main` checks locally, from a full clone:

```sh
git fetch origin main --tags
git switch --detach v<version>
scripts/check-release.sh v<version>
```

Output: `ok: tag v<version> matches the version, and commit <sha> is on refs/remotes/origin/main.` With a wrong tag or a commit that is not on `main`, it prints `error: ...` and exits with 1.

The Actions pins of `release.yml` (full commit SHA, tag in a comment) are updated by hand, as those of `ci.yml`. PyPI never accepts a file name twice: after a failed or partial publication, publish the next version number.
