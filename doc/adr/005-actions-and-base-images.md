# ADR-005: The pinned actions are audited at each release, not the base images

| Field | Value |
| --- | --- |
| Status | Accepted |
| Date | 2026-12-01 |
| The facts are on | [How it is built and checked](../project/how-it-is-built.md#before-a-release) and [section 9 of the developer guide](https://github.com/tryph0n/django-reststroke/blob/main/CONTRIBUTING.md#9-publish-a-version) |

In short:

- Before each release, a person runs the online audits of zizmor on the actions pinned by SHA ([The online audits of zizmor](#a-person-runs-the-online-audits-of-zizmor-before-each-release)).
- No tool watches the base images of the containers, because none of them reaches a {term}`host` ([The base images](#no-tool-watches-the-base-images)).

## Context

Dependabot alerts report no known flaw in a GitHub Action pinned by SHA. No tool of the repository watches the base images of its containers. The decisions made while the repository was private accepted this gap until it opened.

Dependabot says: *"For GitHub Actions, alerts are only generated for actions that use semantic versioning, not SHA versioning."* The zizmor audit `known-vulnerable-actions` does watch these actions, but only with a GitHub token. The header of `.pre-commit-config.yaml` says: *"With no token, zizmor runs offline."*

## Decision

### A person runs the online audits of zizmor before each release

Before each release, a person runs zizmor with its online audits and a GitHub token: step 3 of [section 9 of the developer guide](https://github.com/tryph0n/django-reststroke/blob/main/CONTRIBUTING.md#9-publish-a-version). The release waits until zizmor reports no known flaw in an action.

Why:

- Dependabot alerts do not watch these actions, and `known-vulnerable-actions` does.
- A person decides when and what to update, and no pull request or job starts without them. So the check is a run by a person.
- The release workflow holds the right to publish, so a flaw in an action matters most at a release.

### No tool watches the base images

The base images below are not watched. Each row is one image in one file.

| Image | File | Where in the file |
| --- | --- | --- |
| `debian` | `docker/toolchain/Dockerfile` | The stage `base`, its `FROM` line |
| `ghcr.io/astral-sh/uv` | `docker/toolchain/Dockerfile` | The stage `base`, its `COPY --from` line |
| `postgres` | `.github/workflows/ci.yml` | The service `postgres` of the job `test` |
| `postgres` | `.github/workflows/newest.yml` | The service `postgres` of the job `test`, tag `postgres:16` |
| `postgres` | `compose.yaml` | The service `db` |
| `postgres` | `examples/minimal_host/compose.yaml`, the folder of "Start without a Django project" | The service `db` |
| The MCP Inspector image, `ghcr.io/modelcontextprotocol/inspector` | `compose.yaml` | The service `inspector` |
| `alpine/socat` | `compose.yaml` | The service `inspector-relay` |
| The Keycloak image | `compose.signin.yaml`, the demo of the {term}`sign-in mode` | The service `keycloak` |
| `alpine/socat` | `compose.signin.yaml` | The service `gate-relay` |
| The Keycloak image | `docker/idp-https/compose.yaml`, the check of the sign-in mode over HTTPS | The service `keycloak` |
| `nginx` | `docker/idp-https/compose.yaml` | The service `proxy` |

Why:

- No image of the repository reaches a host: the package ships no image.
- The CI jobs that use these images have no secret and only read rights.
- The demo runs on the machine of the developer.

## Options not chosen

| Option | Why not |
| --- | --- |
| Dependabot alerts for the actions | They do not watch an action pinned by SHA. |
| A CI job or a Dependabot pull request that runs the audit | No pull request or job starts without a person. |
| A tool that watches the base images | No image of the repository reaches a host. |

## Consequences

- A release needs a person with a GitHub token, for the online audits of zizmor.
- The decision on the base images is made again when the project publishes an image.

## Evidence

:::{dropdown} The code and the sources
- Code: the stage `base` of `docker/toolchain/Dockerfile`; the service `postgres` of `.github/workflows/ci.yml` and of `.github/workflows/newest.yml`, each with `zizmor: ignore[unpinned-images]`; `compose.yaml`, `examples/minimal_host/compose.yaml`, `compose.signin.yaml` and `docker/idp-https/compose.yaml`; the job `publish` of `.github/workflows/release.yml` (the environment `pypi` and `id-token: write`); the header of `.pre-commit-config.yaml` (the token of zizmor).
- The command: step 3 of section 9 of `CONTRIBUTING.md`.
- Sources:
  - GitHub, Dependabot alerts, limitations: https://docs.github.com/en/code-security/concepts/supply-chain-security/dependabot-alerts#limitations
  - zizmor audits, `known-vulnerable-actions`: https://docs.zizmor.sh/audits/#known-vulnerable-actions
:::
