# ADR-005: Known flaws in pinned actions and in base images

- **Status:** accepted
- **Date:** 2026-12-01
- **Issue:** #287 (T3.5, repository files for the opening)

## Context

T0.4 (#8), T0.5 (#9) and T0.11 (#111) accepted a gap while the repository is private: no tool reports a known flaw in an action pinned by SHA or in a base image of a container. T0.4 says that the gap is accepted *"until M3"* and that it is *"decided again when the repository opens"* (T3.1). This ADR is that decision. It replaces the three earlier ones on this point.

Dependabot alerts do not watch the actions pinned by SHA. Source, GitHub: *"For GitHub Actions, alerts are only generated for actions that use semantic versioning, not SHA versioning."* ([Dependabot alerts, limitations](https://docs.github.com/en/code-security/concepts/supply-chain-security/dependabot-alerts#limitations)). The zizmor audit `known-vulnerable-actions` does watch them ([zizmor audits](https://docs.zizmor.sh/audits/#known-vulnerable-actions)), but it runs only with a GitHub token: *"With no token, zizmor runs offline."* (`.pre-commit-config.yaml`, lines 12 to 15).

## Decision

### Actions pinned by SHA

- Before each release, a person runs zizmor with its online audits, with a GitHub token (command in `CONTRIBUTING.md`, section 9). The release waits until zizmor reports no known flaw in an action.
- Reasons:
  - Dependabot alerts do not watch these actions, and `known-vulnerable-actions` does (see Context).
  - T0.4 (#8) says that *"a person decides when and what to update, and no PR or job starts without them"*. So the check is a run by a person, not a CI job or a Dependabot PR.
  - The release workflow holds the right to publish (T3.2.1, release workflow). A flaw in an action matters most at a release.

### Base images

The base images are not watched. They are:

- `debian` and `ghcr.io/astral-sh/uv` in `docker/toolchain/Dockerfile`, in the stage `base`: its `FROM` line and its `COPY --from` line;
- `postgres` in `.github/workflows/ci.yml` (the service `postgres` of the job `test`), in `.github/workflows/newest.yml` (the same service, tag `postgres:16`) and in `compose.yaml` (the service `db`);
- the MCP Inspector image (`ghcr.io/modelcontextprotocol/inspector`, service `inspector`) and `alpine/socat` (`inspector-relay`) in `compose.yaml`;
- the Keycloak image (`keycloak`) and `alpine/socat` (`gate-relay`) in `compose.signin.yaml`, the demo of the sign-in mode;
- the Keycloak image (`keycloak`) and `nginx` (`proxy`) in `docker/idp-https/compose.yaml`, the check of the sign-in mode over HTTPS.

Reasons: no image of the repository reaches a host.

- The package ships no image.
- The CI jobs that use these images have no secret and only read rights.
- The demo runs on the machine of the developer.

### When this is decided again

The decision on the base images is made again when the project publishes an image.
