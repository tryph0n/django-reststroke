# Two images, so that each version is written once: both start from the base
# stage (the Debian image and uv), and both install the Python of
# .python-version.
# - toolchain, the last stage, so the default target: the system tools that
#   uv.lock cannot pin, for the checks that need them. scripts/toolchain.sh
#   builds it with its build arguments and runs a command in it.
# - demo: the image of the web, scheduler, tools, gate and agent
#   services (with the gate extra, for the tool server, the gate and the
#   agents, and the group example, for the two LangGraph agents of
#   demo/langgraph_demo); compose.yaml builds it from the repository root.
# The toolchain build skips the demo stage, which needs the repository root as
# its context: this needs BuildKit, the default builder since Docker Engine 23.0.
# To change a digest:
#   docker buildx imagetools inspect <image>:<tag>
FROM debian:trixie-20261104-slim@sha256:a72b4433de1cf7d6bae0c4cee74d0547f58601a643b3375f070c51600d63b6b2 AS base

# The uv image of UV_VERSION (.github/uv-version.txt). The toolchain build
# fails when the digest gives another version.
COPY --from=ghcr.io/astral-sh/uv@sha256:63f073253f2826c7776cfd6072c08003422c4ada0ed87c7edc734ad2358f2c7f /uv /uvx /bin/
ENV UV_PYTHON_INSTALL_DIR=/opt/python

FROM base AS demo
# The Debian image has the time zone data (tzdata) that the Paris time zone of
# the demo needs. It has no certificate authorities: ca-certificates gives the
# authorities of Debian, which the TLS of each Python program of the image
# reads (the agents reach the model provider with them). No version is pinned:
# Debian replaces the package at an update, and a pin would break the build.
# No path into .venv is set in SSL_CERT_FILE: it changes with the Python version
# and would hide the fault from another program of the image.
RUN apt-get update \
    && apt-get install -y --no-install-recommends ca-certificates \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /app
# The Python of .python-version, then exactly uv.lock: reststroke and the demo
# group, with no development tool. The dependencies come before the code, so
# that a change of the code reuses their layer.
COPY .python-version pyproject.toml uv.lock ./
RUN uv python install --no-bin --no-cache \
    && uv sync --locked --no-dev --group demo --group example --extra gate --no-install-project --no-cache
COPY README.md LICENSE ./
COPY src src
RUN uv sync --locked --no-dev --group demo --group example --extra gate --no-editable --compile-bytecode --no-cache
COPY demo demo
# The LangGraph example, which the two LangGraph agents of the demo import.
COPY examples examples
ENV PATH=/app/.venv/bin:$PATH \
    PYTHONPATH=/app/examples \
    PYTHONUNBUFFERED=1
USER nobody
WORKDIR /app/demo

FROM base AS toolchain
# Debian keeps one gettext version in each release: when this version no
# longer installs, change it to the version of the release.
RUN apt-get update \
    && apt-get install -y --no-install-recommends gettext=0.23.1-2 \
    && rm -rf /var/lib/apt/lists/*

ARG UV_VERSION
RUN version="$(uv self version --short)" \
    && if [ "$version" != "$UV_VERSION" ]; then \
        echo "The uv image gives uv $version, not UV_VERSION ($UV_VERSION): change its digest." >&2; \
        exit 1; \
    fi

# The Python of .python-version, as on the machines and in the lint job.
ARG PYTHON_VERSION
RUN uv python install --no-bin --no-cache "$PYTHON_VERSION"

# The commands run as the host user, with the repository mounted at /src:
# HOME, the uv cache and the virtual environment stay outside the mount (the
# host .venv is for the host platform), and uv uses only the Python above.
ENV HOME=/tmp \
    UV_CACHE_DIR=/tmp/uv-cache \
    UV_PROJECT_ENVIRONMENT=/tmp/venv \
    UV_PYTHON_DOWNLOADS=never
WORKDIR /src
