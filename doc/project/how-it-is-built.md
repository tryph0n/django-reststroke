# How it is built and checked

This page shows how the project proves that it works, from a commit to a version on PyPI. Each fact links to its file, because the file is the reference.

```{figure} ../diagrams/build-checks.drawio.png
:width: 100%
:alt: From a commit to PyPI, in five stages from left to right. 1, Commit: a person commits; the local hooks (prek) run before the commit (ruff-check, ruff-format, uv-lock, django-migrations, django-check-test-settings, django-check-deploy, package, translations, diagrams, zizmor, actionlint) and on the message (commit-message). 2, Pull request: a person opens or updates the pull request; the workflow PR runs its job Title and description; the workflow CI runs Lint and build, Test (Python, Django), the demo jobs (Demo isolation and replay, then the MCP Inspector; Demo sign-in mode; Demo real mode), Sign-in mode over HTTPS and Start without Django. 3, Push to main: a person merges the pull request, and CI runs each job again on main. 4, Before a release: a person starts Newest versions, which runs Test the newest versions (Python), and a person runs zizmor with its online audits. 5, Release: a person publishes a GitHub Release, and the workflow Release runs Check and build, then Publish on PyPI. Legend: lilac, a person does it; blue, runs by itself; a white frame, a workflow, or the local hooks.

From a commit to PyPI: at each stage, what a person does and what runs by itself.
```

## Before a commit

Before each commit, prek runs the local hooks of [`.pre-commit-config.yaml`](https://github.com/tryph0n/django-reststroke/blob/main/.pre-commit-config.yaml), also before a merge commit that git makes with no conflict. Each hook runs only when the commit changes a file that it checks or that configures it. The developer guide gives the command that installs them ([section 8](https://github.com/tryph0n/django-reststroke/blob/main/CONTRIBUTING.md#8-install-the-local-hooks)), and the commands of the tests and checks ([section 7](https://github.com/tryph0n/django-reststroke/blob/main/CONTRIBUTING.md#7-run-the-tests-and-checks)).

The hooks, in their order, and what each one checks:

| Hook | What it checks |
| --- | --- |
| `ruff-check` | The Ruff lint of the Python code. |
| `ruff-format` | The Python code is in the format of Ruff. |
| `uv-lock` | `uv.lock` is up to date with `pyproject.toml`. |
| `django-migrations` | No migration is missing, on the demo settings and on the test settings, and each migration file is in the commit. |
| `django-check-test-settings` | The system checks of Django on the test settings; a warning fails it. |
| `django-check-deploy` | The deployment checks of Django on the demo settings. |
| `package` | The package builds. |
| `translations` | The French catalog is complete, up to date and in the wheel. It runs in the toolchain image, so it needs Docker. |
| `diagrams` | Each PNG of `doc/diagrams/` holds the text of its source. |
| `zizmor` | The security of the workflows, with the online audits when it finds a GitHub token. |
| `actionlint` | The workflows are valid. |
| `commit-message` | The commit message follows Conventional Commits 1.0.0, with the rule of the workflow "PR". It also accepts the messages that git writes, for example of a `fixup!` commit. |

`git commit --no-verify` skips the hooks. The CI stays the guarantee: it runs each of these checks again, except zizmor and actionlint. A person runs zizmor before a release, and the workflow "PR" does the message check on each commit of a pull request (both below).

## Tests

- The tests run on PostgreSQL, on their own settings and their own user model, which has no field `username` ([`tests/testproject/settings.py`](https://github.com/tryph0n/django-reststroke/blob/main/tests/testproject/settings.py), [`tests/testproject/models.py`](https://github.com/tryph0n/django-reststroke/blob/main/tests/testproject/models.py), [`pyproject.toml`](https://github.com/tryph0n/django-reststroke/blob/main/pyproject.toml), section `[tool.pytest]`). They do not use the demo.
- The tests run on several workers (`pytest -n auto`, pytest-xdist), one for each CPU of the runner, and each worker has its own test database in the one PostgreSQL server of the job. The cells of the test matrix and the run "Newest versions" run both suites this way. The gate tests take their ports from a range of their worker, so no two workers take the same port.
- A test of concurrent requests starts two threads that wait at a barrier (`threading.Barrier`). Then they decide, activate, forward or arrive at the same time, and the test checks that only one counts. See [`tests/test_decisions.py`](https://github.com/tryph0n/django-reststroke/blob/main/tests/test_decisions.py), [`tests/test_activation.py`](https://github.com/tryph0n/django-reststroke/blob/main/tests/test_activation.py), [`tests/test_forward.py`](https://github.com/tryph0n/django-reststroke/blob/main/tests/test_forward.py), [`tests/test_daily_limit.py`](https://github.com/tryph0n/django-reststroke/blob/main/tests/test_daily_limit.py) and [`tests/test_rules.py`](https://github.com/tryph0n/django-reststroke/blob/main/tests/test_rules.py).
- The tests of the {term}`gate` run the real gate in the test process, through an {term}`MCP` client ([`tests/gate/`](https://github.com/tryph0n/django-reststroke/tree/main/tests/gate)).
- The tests of the demo are in `demo/tests/`, a second pytest run with its own configuration, because one pytest process has one Django settings module. The end-to-end tests of the demo run against a live Django server ([`demo/tests/test_demo_e2e.py`](https://github.com/tryph0n/django-reststroke/blob/v0.1.0/demo/tests/test_demo_e2e.py)).
- The demo tests of the rule of the {term}`sign-in ways <sign-in way>` that open reststroke run a second time, with `DEMO_ALLAUTH_SIGN_IN` on ([`demo/tests/test_demo_deciding_rule.py`](https://github.com/tryph0n/django-reststroke/blob/v0.1.0/demo/tests/test_demo_deciding_rule.py)). Django reads its settings once, so the setting needs its own run, the last step of the cell Python 3.15 with Django 6.1, the only cell that runs the demo tests: the demo runs from `uv.lock` in its own image, so the lower bounds and Django 5.2 of the other cells never apply to it.
- A warning fails a test, so that the removal of a deprecated feature does not show up all at once ([`pyproject.toml`](https://github.com/tryph0n/django-reststroke/blob/main/pyproject.toml), `filterwarnings`).

## Continuous integration

The workflow "CI" ([`.github/workflows/ci.yml`](https://github.com/tryph0n/django-reststroke/blob/main/.github/workflows/ci.yml)) runs on each pull request, on each push to `main` and on a manual start. For a pull request from a fork, the run of this repository waits for the approval of the maintainer, again after each push; the contributor also runs it in their own fork by a manual start ([Propose a change from a fork](https://github.com/tryph0n/django-reststroke/blob/main/CONTRIBUTING.md#10-propose-a-change-from-a-fork)). The table gives each of its jobs.

| Job | What it checks |
| --- | --- |
| "Lint and build" | Ruff lint and format, the site with warnings as errors, the diagrams against their sources, the package build, the toolchain image and the French catalog. |
| "Test (Python, Django)" | In each cell of the test matrix (below): the migrations, the system and deployment checks of Django and the tests; the demo tests in one cell only. |
| "Demo isolation and replay" | The demo in Docker Compose: the isolation of its containers, the replay of the scripted {term}`agent`, then a call through the MCP Inspector. |
| "Demo sign-in mode" | The demo with Keycloak: its isolation, then the agent with the {term}`token` of a known user, of an unknown user, and with no token. |
| "Sign-in mode over HTTPS" | The gate behind TLS and Keycloak over HTTPS, as a {term}`host` runs them, in six cases. |
| "Demo real mode" | The demo with its egress proxy: the isolation of its containers, and the TLS handshake of each agent with the model provider, with a made-up value in place of the key of the model provider. |
| "Start without Django" | The page [Start without a Django project](../getting-started/start-without-django.md) on a fresh copy of its folder: one call waits, a person accepts it in the inbox, and the agent gets the result of the tool. |

:::{dropdown} The cells of the test matrix
- Python 3.12 and 3.15, with the versions of `uv.lock` and Django 6.1.
- Python 3.14, with the newest Django 5.2. Python 3.14 is the newest that Django 5.2 supports, so no cell crosses 5.2 with 3.15.
- Python 3.12, with the lowest versions that the bounds of the direct dependencies allow (`--resolution lowest-direct`), Django 5.2.0 included.
- Python 3.12 and 3.15, with the newest Django 6.1 or 6.2, pre-releases included. A failure of these cells does not fail the run (`continue-on-error`). While they install a Django of the same minor version as the main cells (6.1 today), they log the version and skip the migrations, the checks and the tests, because they would repeat the main cells; they test again from the first Django of a newer minor version, and when the version is unreadable. The tests run on PostgreSQL 16 only in the run "Newest versions" until then.
- The database is the oldest PostgreSQL that the Django of the cell supports. That is 14 for Django 5.2 and for the lowest versions, 15 for Django 6.1, 16 for the newest Django.
- Each cell, except a skipped "Django latest" cell, checks that the migrations are up to date, on the demo settings and on the test settings. It runs the system checks of Django on the test settings, where a warning fails the step, and the deployment checks on the demo settings.
:::

:::{dropdown} What the demo jobs and the HTTPS job check
- "Demo isolation and replay" starts the demo with Docker Compose. Then [`scripts/demo_check.sh`](https://github.com/tryph0n/django-reststroke/blob/main/scripts/demo_check.sh) checks that each agent reaches only the gate. It also checks that no agent and no Django container reads the {term}`gate key` or a {term}`tool key`.
- [`scripts/demo_replay.sh`](https://github.com/tryph0n/django-reststroke/blob/main/scripts/demo_replay.sh) replays the scripted agent, with Django up and with Django stopped. [`scripts/demo_inspector.sh`](https://github.com/tryph0n/django-reststroke/blob/main/scripts/demo_inspector.sh) plays an agent with the CLI of the MCP Inspector. It lists the tools of the gate, calls a tool that waits, has a person accept the call, and reads the result. The job plays both scripts in French, then in English on a new database.
- "Demo sign-in mode" starts the demo with the override `compose.signin.yaml`: the gate checks the token of the user, with Keycloak as the {term}`authorization server`. It runs `scripts/demo_check.sh` on it, then [`scripts/demo_sign_in.sh`](https://github.com/tryph0n/django-reststroke/blob/main/scripts/demo_sign_in.sh).
- In that script, the token of `alice@acme.example` gets the answers of the replay, each call proven by a sign-in. The token of `eve@acme.example`, who has no account in reststroke, gets `not_allowed`, and no token gets 401. The job masks each token in its log.
- "Sign-in mode over HTTPS" runs [`docker/idp-https/check.sh`](https://github.com/tryph0n/django-reststroke/blob/main/docker/idp-https/check.sh). It starts Keycloak in production mode over HTTPS, with a test certificate authority made for the run. The gate runs behind an nginx proxy with TLS, with `https` URLs and no `allow_plain_http`, and trusts the test authority through `SSL_CERT_FILE`.
- Its six cases:
  - the token of the listed client gets 200 on `initialize`;
  - the token of the other client gets 401;
  - a request with no token gets 401, with the pointer to the protected resource metadata;
  - that metadata gives the `https` `resource_url` and issuer;
  - the log holds the start line in {term}`sign-in mode` and no `plain_http` warning;
  - a gate without the trust of the test authority gives 401 and the warning `signing_keys_fetch_failed`.
- The script fails when a case fails or a service does not answer in time, and it removes its containers also then.
- "Demo real mode" starts the demo with the override `compose.real.yaml` and runs `scripts/demo_check.sh` on it. A file of a made-up value stands in place of the key.
- There, each LangGraph agent reaches the egress proxy, and the proxy tunnels only `api.anthropic.com:443`. No agent reaches the provider without it, by name or by address. Only the two LangGraph agents read the key file. Each agent also makes the TLS handshake with `api.anthropic.com:443` through the proxy, with the certificate authorities that its client of the model reads (no request and no key is sent), so the job fails when the image has no certificate authorities.
- "Start without Django" runs [`scripts/check_minimal_host.py`](https://github.com/tryph0n/django-reststroke/blob/main/scripts/check_minimal_host.py). It copies `examples/minimal_host/` and installs reststroke from the commit in place of the release of the page. It then does the steps of the page, with the admin forms and the inbox as a person uses them, and fails when the tool server answers a request with no key with another status than 401, when the call does not wait, or when the final answer is not the result of the tool. It also fails when the pin of `requirements.txt` differs from the version of `pyproject.toml`.
- The demo guide gives the commands and the output of each script: [Checks with no person](https://github.com/tryph0n/django-reststroke/blob/v0.1.0/demo/README.md#checks-with-no-person), [Sign-in mode](https://github.com/tryph0n/django-reststroke/blob/v0.1.0/demo/README.md#sign-in-mode) and [Real mode](https://github.com/tryph0n/django-reststroke/blob/v0.1.0/demo/README.md#real-mode).
:::

The workflow "PR" ([`.github/workflows/pr.yml`](https://github.com/tryph0n/django-reststroke/blob/main/.github/workflows/pr.yml)) checks that the title of a pull request follows Conventional Commits 1.0.0, and that its description cites its issue (`Closes #N`). It also runs [`scripts/check-commits.sh`](https://github.com/tryph0n/django-reststroke/blob/main/scripts/check-commits.sh) on the commits of the branch, because the merge keeps each one on `main`: each subject follows the same rule, no `fixup!`, `squash!` or `amend!` commit stays, and no commit is a merge commit. The check fails when it cannot read the commits.

The maintainer merges a pull request with a merge commit: `git log` shows each of its commits on `main`, and `git log --first-parent` shows one line for each pull request. Before this rule, a squash merge made one commit of each pull request. The developer guide says how to put the commits of a branch in order before the merge ([section 11](https://github.com/tryph0n/django-reststroke/blob/main/CONTRIBUTING.md#11-put-the-commits-in-order-before-the-merge)).

## Before a release

A person starts the workflow "Newest versions" ([`.github/workflows/newest.yml`](https://github.com/tryph0n/django-reststroke/blob/main/.github/workflows/newest.yml)) on the branch of the release pull request. It installs the newest versions that the bounds of `pyproject.toml` allow, as a host does, not those of `uv.lock`: `uv sync --upgrade --all-extras --group example`. The release waits until both of its cells (Python 3.12 and 3.15) pass ([section 9 of the developer guide](https://github.com/tryph0n/django-reststroke/blob/main/CONTRIBUTING.md#9-publish-a-version), step 2).

It runs on Python 3.12 and 3.15, with PostgreSQL 16, and lists the installed versions in the run summary. Then it runs the checks, the tests and the demo tests of a Test cell, but not the second run of the rule tests.

A person also runs zizmor with its online audits (step 3 of the same section). The release waits until zizmor reports no known flaw in a GitHub Action pinned by SHA, because Dependabot alerts do not watch these actions ([ADR-005](../adr/005-actions-and-base-images.md)).

## Release

The workflow [`.github/workflows/release.yml`](https://github.com/tryph0n/django-reststroke/blob/main/.github/workflows/release.yml) runs on a published GitHub Release.

- The job "Check and build" checks that the tag is `v` plus the version, and that its commit is on `main`. Then it builds the package.
- It searches the runtime dependencies and each extra for known vulnerabilities with `pip-audit`, at the versions of `uv.lock`, without the development groups. Then it prints the SHA-256 of each built file in the run summary.
- The job "Publish on PyPI" publishes the files of the build job to PyPI by Trusted Publishing, with no stored token, in the environment `pypi`. The publish action, `pypa/gh-action-pypi-publish` v1.14.3, makes and uploads signed attestations of each file by default, with Trusted Publishing ([its README](https://github.com/pypa/gh-action-pypi-publish/blob/v1.14.3/README.md#generating-and-uploading-attestations)).
