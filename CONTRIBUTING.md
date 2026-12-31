# Developer guide

A pull request that changes how to install, run or check the project also updates this guide and the pages of the documentation site that describe it: the install steps (`doc/getting-started/install.md`), the gate how-to (`doc/how-to/gate-and-agent.md`) and the settings (`doc/reference/settings.md`). A pull request that changes how to start or play the demo updates `demo/README.md`.

A pull request that adds, moves or removes a package of `src/reststroke/` updates [the map of the code](doc/project/code-map.md). No test checks it.

A pull request that adds or removes a part, a route between parts or a key holder, or that adds a new key of a part, also updates the diagrams of the path of a tool call: `doc/diagrams/call-path-readme.drawio.png` (`README.md`, section "How a tool call passes"), `doc/diagrams/call-path-activity.drawio.png` (`doc/explanation/how-it-works.md`, the dropdown "The full path of a call" at the end) and `doc/diagrams/call-path-sequence.drawio.png` (ADR-004, section "Decision"). The diagram of the trust boundaries, `doc/diagrams/trust-boundaries.drawio.png` (`doc/explanation/guarantees-map.md`, after the introduction), joins this rule (a part, a route between parts, a key holder or a key) and also changes with a flow that leaves the host. The diagram of the personal data, `doc/diagrams/personal-data.drawio.png` (`doc/how-to/personal-data.md`, at the top), changes with a content field, a retention setting, a removal command or a flow out of the database. A pull request that adds or removes a check of a tool call, or changes the answer that a check gives when it fails, updates the band of the checks, `doc/diagrams/call-checks.drawio.png` (`doc/explanation/how-it-works.md`, at the top). A pull request that adds, removes or renames a workflow, a job of a workflow or a local hook updates the path from a commit to PyPI, `doc/diagrams/build-checks.drawio.png` (`doc/project/how-it-is-built.md`, at the top). A pull request that adds or removes a service, a network, a published port or a secret in a Compose file of the demo (`compose.yaml`, `compose.real.yaml`) also updates `doc/diagrams/demo-containers.drawio.png` (`demo/README.md`, section "The containers"), because a diagram that no rule keeps up to date goes false at the next change of the demo. A pull request that changes the steps of "The workflow" in `README.md` updates `doc/diagrams/workflow.drawio.png`. Each diagram is a pair in `doc/diagrams/`: the text source `<name>.drawio` (one element per line, so that a pull request shows the changed cells) and the PNG `<name>.drawio.png` exported from it. To change a diagram, edit the source (in draw.io, or as text), run `scripts/diagrams.sh` (or `scripts/diagrams.sh <name>`), and commit both files. The export needs draw.io desktop 30.2.4 or later (older versions write the copy of the diagram in a form that strict PNG readers refuse, or cannot read it back) and a display, or `xvfb-run` when `DISPLAY` is not set; the script unsets `DBUS_SESSION_BUS_ADDRESS`, which hangs the export on WSL2. `scripts/check_diagrams.py` checks, with no draw.io, that each PNG holds the text of its source; prek runs it on each commit that changes a file of `doc/diagrams/`, and the job "Lint and build" runs it too.

A pull request that changes a screen, a label or a demo text of a clip of `doc/clips/` follows [rule 21 of "Write the docs"](doc/project/write-the-docs.md#clips).

## 1. Prerequisites

- git, with `user.name` and `user.email` set (`git config user.email`), and bash.
- [uv](https://docs.astral.sh/uv/getting-started/installation/) 0.14.x, required: `uv --version` → `uv 0.14.<n>`. CI version: `.github/uv-version.txt`. To move a machine to it: `uv self update <version>` after the standalone installer; after another install method (pip, Homebrew, a package manager), the upgrade command of that method, because [self-update is disabled there](https://docs.astral.sh/uv/getting-started/installation/#upgrading-uv).
- [Docker Engine](https://docs.docker.com/engine/install/) 28.0 or later, with Compose and Buildx, [without sudo](https://docs.docker.com/engine/install/linux-postinstall/#manage-docker-as-a-non-root-user): `docker version --format '{{.Server.Version}}'`. Before 28.0, the local network can reach the database (`compose.yaml`).
- [gh](https://cli.github.com/) or an SSH key on GitHub.

A login is not needed to clone or to run the steps below. It is needed for four actions: a push of a branch (for a pull request), `gh repo fork` (section 10), `gh workflow run` (sections 9 and 10), and the online audits of zizmor (section 9). GitHub refuses a git password, so log in in one of these ways:

- HTTPS: run `gh auth login`, choose HTTPS, answer yes to `Authenticate Git with your GitHub credentials?`.
- SSH: add an SSH key to your GitHub account, and use the remote `git@github.com:tryph0n/django-reststroke.git`, or the one of your fork (section 10).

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

This installs the package, the extra `gate` and the group `dev` (which holds `demo`, `lint` and the test tool Hypothesis). It removes from `.venv` the packages of the other groups (`docs`, `release`, `hooks`, `spikes`, `example`). `uv sync` is exact: it removes each package that it does not select. It keeps prek, which the installed git hooks call, because prek is in `dev`; the group `hooks` holds only `actionlint-py` and `shellcheck-py`. A command that needs one of these groups installs it again with `uv run --locked --only-group <group>` (`uv run --locked --group spikes` for the spikes, `uv run --locked --extra gate --group example` for the LangGraph example, which also needs `fastmcp` from the extra `gate`), because `uv run` adds packages and removes none. The commands of sections 7 and 9 and the local hooks (`.pre-commit-config.yaml`) already do so.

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

## 6. Run the demo

The demo runs in Docker, or on the development server of your machine after sections 1 to 5. Its steps, the sign-in mode and the real mode are in [`demo/README.md`](demo/README.md).

## 7. Run the tests and checks

```sh
uv run --locked --env-file .env pytest -n auto
uv run --locked --env-file .env pytest -n auto demo/tests
uv run --locked prek run --all-files
```

Output: `<n> passed` for each of the two test runs, then `Passed` per check. The first run tests reststroke (`tests/`) on its own settings and its own user model (`tests/testproject/`), which do not use the demo. The second runs the tests of the demo (`demo/tests/`) on the settings of the demo: one pytest process configures Django once, so the two runs are separate, each with its own configuration (`demo/tests/pytest.toml` for the demo). `-n auto` (pytest-xdist) runs the tests on one worker for each CPU that the process may use (4 on a runner of the CI; a machine with more than 56 CPUs needs `-n 8` or similar, because the ports of the gate tests of worker 56 and above would pass 32767), and each worker has its own test database in the same PostgreSQL server, which pytest-django creates and drops. The CI and the run "Newest versions" use `-n auto` too, and the log of each run gives the number of workers (`created: <n>/<n> workers`). To run one test with no workers (for a debugger, or to read its output), give `-n 0`: `uv run --locked --env-file .env pytest -n 0 tests/test_rules.py`. The CI runs the first in each cell of its test matrix, and the second only in the cell Python 3.15 with Django 6.1: the demo runs from `uv.lock` in its own image, so the other cells would repeat it.

- The first run is slower: it builds a Docker image.
- After a new migration, run `uv run --locked ruff format` once.
- The system checks of Django run on the test project with `uv run --locked --no-env-file django-admin check --fail-level WARNING --pythonpath tests --settings testproject.settings`. Prek, each cell of the test matrix (except a cell "Django latest" that skips its tests, below) and the run "Newest versions" start it. A warning fails it, and it needs no database server. It is plain `check`, not `--deploy`: the test project has no production settings.
- The tests of the LangGraph example (`tests/test_langgraph_example.py` and `tests/test_langgraph_wait.py`, code in `examples/langgraph_agent/`) skip themselves when the group `example` is not installed, because `uv sync --locked --all-extras` removes it. Run them with `uv run --locked --all-extras --group example --env-file .env pytest tests/test_langgraph_example.py tests/test_langgraph_wait.py`. The CI installs the group, so the tests run there on each Python version and in the lowest-direct job. The example runs with no model key: a scripted model plays four calls to the tool server of the example. To run it against your own gate, follow [Connect a LangGraph agent to the gate](https://django-reststroke.readthedocs.io/en/latest/how-to/langgraph-agent.html), step 2. The code that sends a call and waits is in the package (`reststroke.gate.agent_side`), and its tests (`tests/test_agent_side.py`) need only the extra `gate`, so they run in the normal suite.
- The tests of the recipes of the FastMCP client, the OpenAI Agents SDK and Pydantic AI (`tests/test_agent_stacks.py`, code in `examples/agent_stacks/`) run against a real gate and a live reststroke: `uv run --locked --all-extras --group example --env-file .env pytest tests/test_agent_stacks.py`. The FastMCP test needs only the extra `gate`; the OpenAI and Pydantic AI tests need the group `example` and skip themselves without it. The OpenAI Agents SDK imports as `agents`, which `tests/agents.py` hides in pytest, so its recipe runs in a process of its own with no `tests/` on its path. The lower bound of `openai-agents` in the group has the hook of its recipe, because the lowest-direct job installs it.
- The two LangGraph agents of the demo (`demo/langgraph_demo/`) use the graph of the example, each with its own scripted model. Their tests, `demo/tests/test_langgraph_demo.py`, need the group `example` too: `uv run --locked --all-extras --group example --env-file .env pytest demo/tests/test_langgraph_demo.py`.
- The sign-in mode against a Keycloak over HTTPS, as a host runs it (`docker/idp-https/`): `docker/idp-https/check.sh`. It needs Docker with Compose (28.0 or later), `curl`, `jq`, `openssl` and `uv`, and it pulls the images of Keycloak and nginx (about 750 MB the first time). It starts Keycloak with a test certificate authority and the gate behind an nginx proxy with TLS, runs six cases (the listed client 200, the other client 401, no token 401 with the pointer to the metadata, the metadata over `https`, no `plain_http` warning, no trust of the test authority 401), prints `All 6 cases passed.`, then removes its containers, network and files, also when a case fails. It takes about 1 minute once the images are there. It uses the ports 8443 (Keycloak), 9443 (the proxy) and 18100 (the gate) on 127.0.0.1; change them with `IDP_HTTPS_PORT`, `GATE_PROXY_PORT` and `GATE_PORT`, and the Compose project with `COMPOSE_PROJECT_NAME`. `docker/idp-https/up.sh` and `down.sh` start and stop Keycloak alone, and `token.sh agent-program` prints a token. CI runs it as the job "Sign-in mode over HTTPS".
- The page "Start without a Django project" on a fresh copy of `examples/minimal_host/`: `uv run --no-project python -I scripts/check_minimal_host.py`. It needs Docker with Compose, `uv` and free ports 8000, 8100 and 9001 on 127.0.0.1; `COMPOSE_PROJECT_NAME` sets the Compose project, and it takes about 15 seconds once the PostgreSQL image is there. It starts PostgreSQL, Django, the tool server and the gate, runs the agent program, accepts the call in the inbox, and removes everything, also when a step fails. CI runs it as the job "Start without Django".
- Property tests: `tests/test_call_sequences.py` draws sequences of steps (arrival, acceptance, refusal, change, forward, expiry) with Hypothesis, and checks the guarantees of a call after each step. Its examples are fixed (`derandomize=True`), so a run gives the same result each time. To search other sequences, remove `derandomize=True` from `PROPERTY_TESTS` in your copy; when a sequence fails, Hypothesis prints the shortest one.
- The tests of the audit role (`tests/test_audit_role_runs.py`) create a role in the cluster and switch to it: the database user of the tests must be a superuser, as the users of the demo database and of the CI are (the `postgres` image makes `POSTGRES_USER` a superuser).
- A test makes its persons through the shared helpers of `tests/tools.py` (`person()`, `staff()`, `superuser()`), not with `create_user()`, `create_superuser()` or `get_or_create()` of the user model. The demo tests have their own copy of these helpers (`demo/tests/demo_users.py`), because they leave this repository with the demo: a change of a helper in `tests/` does not reach its copy. A test of a way to make a person (a form, a command, a refusal of the database) may call the user model, because a helper would hide the call that it tests.
- Documentation site: `uv run --locked --only-group docs sphinx-build -W --keep-going doc doc/_build`, then open `doc/_build/index.html`. The build needs no Django and no extra. Read the Docs builds the same site from `.readthedocs.yaml`. A change of a docs page follows the rules of [Write the docs](https://django-reststroke.readthedocs.io/en/latest/project/write-the-docs.html). The home page includes the whole `README.md`, which PyPI also shows: put a section for users there, and a section for contributors in this guide. Each docstring in `src/reststroke` follows the Google style (`Args:`, `Returns:`, `Raises:`); `ruff check` enforces it.
- The newest versions: a host installs the newest versions that the bounds of `pyproject.toml` allow, not `uv.lock`. Before each release, start the run "Newest versions" (step 2 of section 9, "Publish a version"). It installs with `uv sync --upgrade --all-extras --group example`, lists the versions in the run summary, and runs the checks and the tests on Python 3.12 and 3.15. The release waits until both cells (Python 3.12 and 3.15) pass. The button "Run workflow" in the Actions tab starts it too. The same commands run locally, in a copy of the checkout, because `--upgrade` rewrites `uv.lock`: `uv sync --upgrade --all-extras --group example`, then `uv pip freeze`.
- A change of the test matrix needs the same change in the required checks of the ruleset of `main`, which only the owner of the repository edits, because a required check that no job reports blocks each pull request. The cells "Django latest" of the CI install the newest Django that the bound allows, pre-releases included (6.1 until the first 6.2 pre-release), on PostgreSQL 16. While such a cell installs a Django of the same minor version as the main cells (6.1 today), it logs the version and skips its migrations, checks and tests, because it would repeat them; it tests again from the first Django of a newer minor version, and when it cannot read the installed version. The minor version is written once in `ci.yml` (`MAIN_DJANGO_MINOR`), so a change of the main cells changes it there only. Until Django 6.2 final, a red cell does not block a merge. The FastMCP bound stays on the minor that the CI tests (`<4.3`): move it only in a release, after the tests pass on the new minor.
- French catalog: header of `scripts/translations.sh`. Each French text of the catalog uses the typographic apostrophe `’` (U+2019), never the straight `'`, so the pages show one kind; `tests/test_catalog_apostrophe.py` checks it. Each French text of the catalog also uses a no-break space (U+00A0) before `:`, `;`, `!`, `?` and `»`, and after `«`, never an ordinary space, so that a narrow page does not start a line with `:` or `»`; `tests/test_catalog_spaces.py` checks it and names the text. A text that is stored in the database (the purpose of an agent, what to check, a message) keeps its ordinary spaces, because a page shows a no-break space of stored text as `\u00a0`; so does a log line of an agent or the answer of a tool, which a script reads word for word. The French texts of the demo are in `demo/locale/fr/LC_MESSAGES/django.po` and follow the same two rules, emails and command output included; `demo/tests/test_demo_catalog.py` checks it and names the text. The strings of the demo code are English: `demo/tests/test_demo_french_strings.py` fails on a French one and names the file and the line. To add or change a text of the demo, mark it with `gettext_lazy` (or `gettext` or `pgettext` in a function), then run `scripts/toolchain.sh scripts/translations.sh update`, and the same with `check`; its header says how, and `check` fails on a text with no French text or a `fuzzy` one. The templates of the demo mark no text, because Django and django-allauth translate theirs. Architecture decisions: `doc/adr/`.

## 8. Install the local hooks

```sh
uv run --locked prek install
```

Output: `` Installed Git hook at `.git/hooks/pre-commit` ``, then the same for `pre-merge-commit` and `commit-msg`. Each `git commit` then checks the changed files and the message ([Conventional Commits 1.0.0](https://www.conventionalcommits.org/en/v1.0.0/)). `git commit --no-verify` skips the checks. The CI runs each check again, except zizmor and actionlint. No workflow runs these two: a person runs zizmor before a release (section 9). On each pull request, the workflow "PR" checks that the title and the subject of each commit follow Conventional Commits 1.0.0 with the types `build`, `chore`, `ci`, `docs`, `feat`, `fix`, `perf`, `refactor`, `revert`, `style` and `test`, and that the description has a line `Closes #N` of its own. It refuses a `fixup!`, `squash!` or `amend!` commit and a merge commit in the branch, because the merge keeps each commit on `main`. The local hook accepts them, and the subject `Revert "..."` that git writes, because a person can still correct them before the merge. To check the commits on your machine: `git fetch origin main`, then `scripts/check-commits.sh origin/main`. Section 11 says how to correct them.

zizmor runs its online audits only with a GitHub token (`gh auth login` or `GH_TOKEN`). Details: header of `.pre-commit-config.yaml`.

The release steps, including the online audits of zizmor, are in section 9.

## 9. Publish a version

The owner of the repository runs the steps marked "(owner)", because they publish the package.

1. The release pull request, with the title `chore: release v<version>` (the check "PR" accepts a description with no `Closes #N` line only for this title). Before it, the maintainer films again each clip whose screen changed ([rule 21 of "Write the docs"](doc/project/write-the-docs.md#clips)). The pull request names the passing run of "Newest versions" on its branch (step 2) and the result of the online audit of zizmor (step 3), because the release waits until both pass. It sets the version in `pyproject.toml`, in `uv.lock` (run `uv lock`: `uv.lock` holds the version of the project, and a change of `pyproject.toml` alone fails the hook `uv-lock` and the step `uv sync --locked` of the CI) and in the pin of `examples/minimal_host/requirements.txt` (the job "Start without Django" fails when the pin is not that version), and holds the section of the new version of `CHANGELOG.md`, generated from the commits on `main` (git-cliff, locked in the `release` group, settings in `cliff.toml`). It also points each image of `README.md` to the file at the tag `v<version>`. The clip of the README is a `<picture>` of two GIFs (`hidden-instruction.narrow.gif`, `hidden-instruction.wide.gif` in `doc/clips/`), and its diagrams are PNGs of `doc/diagrams/`. The last tag does not hold a new or changed image. So the pull request that brings it gives it the same address on `main` (`https://raw.githubusercontent.com/tryph0n/django-reststroke/main/<path>`), which shows on GitHub just after the merge. The release pull request replaces `main` with the tag in each of these addresses. The page of a version on PyPI then keeps the images of that version. Other PRs do not edit `CHANGELOG.md`:

   ```sh
   uv run --locked --only-group release git-cliff --unreleased --tag v<version> --prepend CHANGELOG.md
   ```

   Output: the new section goes under the heading of `CHANGELOG.md`; the older sections do not change. Run it once: a second run adds a second section. If `main` moved after the first run, remove the section first, run the command again, then make the hand edits again. Each line is the subject of one commit with a link to that commit, because the merge keeps each commit of a pull request. A commit whose subject ends with `(#N)`, the number that a squash merge adds, links to its pull request instead: this is how a pull request reached `main` before the merge kept each commit. So do not end the subject of a commit with the number of an issue: cite the issue in the last lines of the message (`Refs #N`). A merge commit gives no line. Only `feat`, `fix`, `perf`, `revert` and each breaking change (`!`) give a line, and the scope `demo` gives none. Then edit the section by hand: group the lines that tell one change, and remove the line of a change that a later one replaced. To preview the section without a change to the file, leave out `--prepend CHANGELOG.md`.
2. The run "Newest versions" on the branch of the release pull request, because the pull request names a run of the commit that it releases:

   ```sh
   gh workflow run newest.yml --ref <branch>
   ```

   The release waits until both cells of the run pass (see section 7).
3. zizmor with its online audits (it needs a GitHub token, see section 8):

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

   For an alpha, a beta or a release candidate, add `--prerelease` to the command, or select "This is a pre-release" on the web page, so that GitHub does not show it as the latest version.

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

## 10. Propose a change from a fork

Anyone can [open an issue](https://github.com/tryph0n/django-reststroke/issues/new/choose), but today only the collaborators of the repository can open a pull request, because each one needs a review by the only maintainer. An issue is enough to report an error or to propose a change. A vulnerability goes to [`.github/SECURITY.md`](.github/SECURITY.md), never to an issue.

The steps below are for the day when pull requests open to everyone. The CI of this repository does not run at each push of a contributor: the contributor runs it in their own fork, and the maintainer approves one run of this repository on the last commit.

1. Open an issue first, with one of the forms of the button "New issue" (bug, error in the docs, need), because the check "PR" refuses a pull request whose description has no line `Closes #N`.
2. Fork the repository, and turn the workflows on in the tab "Actions" of the fork, because [workflows do not run in forked repositories by default](https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows#workflows-in-forked-repositories). Section 2 clones this repository: in that clone, `gh repo fork --remote` makes the fork `origin` and this repository `upstream`.
3. Push a branch that is up to date with the `main` of this repository (`git fetch upstream`, then `git rebase upstream/main`, because the check "PR" refuses a merge commit in the branch), with its commits in order (section 11), and start "CI" on it. The trigger `push` of the workflow names only `main`, so a push of a branch in the fork starts nothing, and the start is by hand ([run a workflow manually](https://docs.github.com/en/actions/how-tos/manage-workflow-runs/manually-run-a-workflow)): in the fork, "Actions", "CI", "Run workflow", then the branch; or

   ```sh
   gh workflow run ci.yml --repo <account>/django-reststroke --ref <branch>
   ```

   The run costs nothing: standard runners are free in a public repository ([GitHub Actions billing](https://docs.github.com/en/billing/concepts/product-billing/github-actions)).
4. Open the pull request with the link of the green run.
5. The workflows of this repository, "PR" included, wait for the approval of the maintainer ([approve runs from forks](https://docs.github.com/en/actions/how-tos/manage-workflow-runs/approve-runs-from-forks)), again after each push and each edit of the title or the description. When `main` moves, the branch needs an update and a new approved run before the merge. Read the Docs builds the docs of the pull request at once, with no approval. The maintainer reads the change, `.github/workflows/` first, then approves one run on the last commit. The link alone is no proof, because a fork can change its own workflow files.

This works with `ci.yml` as it is: the workflow reads no secret, no variable and no repository name, and each job has only `contents: read`.

## 11. Put the commits in order before the merge

The maintainer merges a pull request with a merge commit, so `main` keeps each commit of the branch as it is, under one commit `Merge pull request #N from <owner>/<branch>` that holds the title of the pull request. A reader can then find, read or take back one change, also when the pull request groups several. It is not a rebase merge, because GitHub then writes the commits again with new identifiers, and `main` would not hold the commits that the CI tested. Before this rule, a squash merge put each pull request on `main` as one commit, with the number of the pull request at the end of its subject.

So each commit of the branch is one real change in one part of the code, its message reads alone, and no commit only corrects an earlier one of the same branch:

1. Commit a correction for the commit that it corrects:

   ```sh
   git commit --fixup=<commit>
   ```

2. Before the merge, and each time `main` moves, rebase the branch. The command puts each correction into its commit. In the list that it opens, you can also change the order of the commits, or reword one with `reword`:

   ```sh
   git fetch origin main
   git rebase -i --autosquash origin/main
   ```

   In a clone of a fork (section 10), the remote is `upstream`, not `origin`. Do not merge `main` into the branch: the check "PR" refuses it, and so it refuses the merge commit that the button "Update branch" of GitHub makes by default.
3. Check the commits as the check "PR" does:

   ```sh
   scripts/check-commits.sh origin/main
   ```

   Output: `ok: each commit between 'origin/main' and HEAD can reach main.` Else it names each commit to correct.
4. Push the branch:

   ```sh
   git push --force-with-lease
   ```

The CI tests the last commit of the branch, not each one.

On `main`, `git log --first-parent` gives one line for each pull request, and `git log` gives each commit. `git revert <commit>` takes back one change, and `git revert -m 1 <merge commit>` a whole pull request. Write the subject of a revert again in the form `revert: <description>`, because the check "PR" refuses the subject `Revert "..."` that git proposes.
