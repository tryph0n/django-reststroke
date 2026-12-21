# How it is built and checked

This page shows how the project proves that it works. Each fact links to its file, because the file is the reference.

## Tests

- The tests run on PostgreSQL, on their own settings and their own user model, which has no field `username` ([`tests/testproject/settings.py`](https://github.com/tryph0n/django-reststroke/blob/main/tests/testproject/settings.py), [`tests/testproject/models.py`](https://github.com/tryph0n/django-reststroke/blob/main/tests/testproject/models.py), [`pyproject.toml`](https://github.com/tryph0n/django-reststroke/blob/main/pyproject.toml), section `[tool.pytest]`). They do not use the demo.
- A test of concurrent requests starts two threads that wait at a barrier (`threading.Barrier`). Then they decide, activate, forward or arrive at the same time, and the test checks that only one counts. See [`tests/test_decisions.py`](https://github.com/tryph0n/django-reststroke/blob/main/tests/test_decisions.py), [`tests/test_activation.py`](https://github.com/tryph0n/django-reststroke/blob/main/tests/test_activation.py), [`tests/test_forward.py`](https://github.com/tryph0n/django-reststroke/blob/main/tests/test_forward.py), [`tests/test_daily_limit.py`](https://github.com/tryph0n/django-reststroke/blob/main/tests/test_daily_limit.py) and [`tests/test_rules.py`](https://github.com/tryph0n/django-reststroke/blob/main/tests/test_rules.py).
- The tests of the gate run the real gate in the test process, through an MCP client ([`tests/gate/`](https://github.com/tryph0n/django-reststroke/tree/main/tests/gate)). The tests of the demo are in `demo/tests/`, a second pytest run with its own configuration, because one pytest process has one Django settings module. The end-to-end tests of the demo run against a live Django server ([`demo/tests/test_demo_e2e.py`](https://github.com/tryph0n/django-reststroke/blob/main/demo/tests/test_demo_e2e.py)).
- A warning fails a test, so that the removal of a deprecated feature does not show up all at once ([`pyproject.toml`](https://github.com/tryph0n/django-reststroke/blob/main/pyproject.toml), `filterwarnings`).

## Continuous integration

The workflow [`.github/workflows/ci.yml`](https://github.com/tryph0n/django-reststroke/blob/main/.github/workflows/ci.yml) runs on each pull request, on each push to `main` and on a manual start. It has four jobs.

- Job "Lint and build": ruff lint and format, the build of this site with warnings as errors, the check that each diagram PNG holds the text of its source (`scripts/check_diagrams.py`), the build of the package, the toolchain image, and the French catalog (complete, up to date and in the wheel).
- Job "Test":
  - Python 3.12 and 3.15, with the versions of `uv.lock` and Django 6.1.
  - Python 3.14, with the newest Django 5.2. Python 3.14 is the newest that Django 5.2 supports, so no cell crosses 5.2 with 3.15.
  - Python 3.12, with the lowest versions that the bounds of the direct dependencies allow (`--resolution lowest-direct`), Django 5.2.0 included.
  - Python 3.12 and 3.15, with the newest Django 6.1 or 6.2, pre-releases included. A failure of these cells does not fail the run (`continue-on-error`).
  - The database is the oldest PostgreSQL that the Django of the cell supports: 14 for Django 5.2 and for the lowest versions, 15 for Django 6.1, 16 for the newest Django.
  - Each cell also checks that the migrations are up to date, on the demo settings and on the test settings, runs the system checks of Django on the test settings (a warning fails the step), and runs the deployment checks of Django on the demo settings.
- Job "Demo isolation and replay": it starts the demo with Docker Compose. It checks the isolation of the containers: the agent reaches only the gate, and only the gate reads the key of the gate ([`scripts/demo_check.sh`](https://github.com/tryph0n/django-reststroke/blob/main/scripts/demo_check.sh)). Then it replays the scripted agent, with Django up and with Django stopped ([`scripts/demo_replay.sh`](https://github.com/tryph0n/django-reststroke/blob/main/scripts/demo_replay.sh)).
- Job "Demo sign-in mode": it starts the demo with the override `compose.signin.yaml` (the gate checks the token of the user, with Keycloak as the dev authorization server). It runs `scripts/demo_check.sh` on it, then [`scripts/demo_sign_in.sh`](https://github.com/tryph0n/django-reststroke/blob/main/scripts/demo_sign_in.sh): the scripted agent with the token of `alice@entreprise.example` (the answers of the replay, each call proven by a sign-in), with the token of `eve@entreprise.example` who has no account in reststroke (`not_allowed`), and with no token (401). The job masks each token in its log.
- Job "Demo real mode": it starts the demo with the override `compose.real.yaml` and runs `scripts/demo_check.sh` on it, with a file of a made-up value in place of the key: each LangGraph agent reaches the egress proxy, the proxy tunnels only `api.anthropic.com:443`, no agent reaches the provider without it, by name or by address, and only the two LangGraph agents read the key file.

The workflow "PR" ([`.github/workflows/pr.yml`](https://github.com/tryph0n/django-reststroke/blob/main/.github/workflows/pr.yml)) checks that the title of a pull request follows Conventional Commits 1.0.0, and that its description cites its issue (`Closes #N`). The squash merge makes them the commit message on `main`.

## Before a release

- A person starts the workflow "Newest versions" ([`.github/workflows/newest.yml`](https://github.com/tryph0n/django-reststroke/blob/main/.github/workflows/newest.yml)). It tests the newest versions that the bounds of `pyproject.toml` allow, as a host installs them, not the versions of `uv.lock`. The release waits until it passes.
- A person runs zizmor with its online audits. The release waits until zizmor reports no known flaw in a GitHub Action pinned by SHA, because Dependabot alerts do not watch these actions ([`CONTRIBUTING.md`](https://github.com/tryph0n/django-reststroke/blob/main/CONTRIBUTING.md), section 10; [ADR-005](https://github.com/tryph0n/django-reststroke/blob/main/doc/adr/005-actions-and-base-images.md)). On each commit that changes a workflow, the local hooks run zizmor and actionlint ([`.pre-commit-config.yaml`](https://github.com/tryph0n/django-reststroke/blob/main/.pre-commit-config.yaml)).

## Release

The workflow [`.github/workflows/release.yml`](https://github.com/tryph0n/django-reststroke/blob/main/.github/workflows/release.yml) runs on a published GitHub Release.

- The build job checks that the tag is `v` plus the version, and that its commit is on `main`. It builds the package and searches the runtime dependencies and the extras for known vulnerabilities with `pip-audit`. Then it prints the SHA-256 of each file.
- The publish job publishes the files of the build job to PyPI by Trusted Publishing, with no stored token, in the environment `pypi`. The publish action uploads attestations by default: "Generating signed digital attestations for all the distribution files and uploading them all together is now on by default for all projects using Trusted Publishing." ([`pypa/gh-action-pypi-publish` v1.14.3](https://github.com/pypa/gh-action-pypi-publish/blob/v1.14.3/README.md#generating-and-uploading-attestations)).
