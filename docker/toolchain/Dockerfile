# Toolchain image: the system tools that uv.lock cannot pin, for the checks
# that need them. scripts/toolchain.sh builds it with its build arguments and
# runs a command in it. To change a digest:
#   docker buildx imagetools inspect <image>:<tag>
FROM debian:trixie-20261104-slim@sha256:a72b4433de1cf7d6bae0c4cee74d0547f58601a643b3375f070c51600d63b6b2

# Debian keeps one gettext version in each release: when this version no
# longer installs, change it to the version of the release.
RUN apt-get update \
    && apt-get install -y --no-install-recommends gettext=0.23.1-2 \
    && rm -rf /var/lib/apt/lists/*

# The uv image of UV_VERSION (.github/workflows/ci.yml). The build fails when
# the digest gives another version.
COPY --from=ghcr.io/astral-sh/uv@sha256:96f40d3904aad8d0bd010539001d36c8e2188b981e1334471a90c4a1d93bb490 /uv /uvx /bin/
ARG UV_VERSION
RUN version="$(uv self version --short)" \
    && if [ "$version" != "$UV_VERSION" ]; then \
        echo "The uv image gives uv $version, not UV_VERSION ($UV_VERSION): change its digest." >&2; \
        exit 1; \
    fi

# The Python of .python-version, as on the machines and in the lint job.
ARG PYTHON_VERSION
ENV UV_PYTHON_INSTALL_DIR=/opt/python
RUN uv python install --no-bin --no-cache "$PYTHON_VERSION"

# The commands run as the host user, with the repository mounted at /src:
# HOME, the uv cache and the virtual environment stay outside the mount (the
# host .venv is for the host platform), and uv uses only the Python above.
ENV HOME=/tmp \
    UV_CACHE_DIR=/tmp/uv-cache \
    UV_PROJECT_ENVIRONMENT=/tmp/venv \
    UV_PYTHON_DOWNLOADS=never
WORKDIR /src
