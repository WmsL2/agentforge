
# Defaults retain development/CI compatibility; production supplies explicit refs.
ARG PYTHON_IMAGE=python:3.12-slim
ARG UV_IMAGE=ghcr.io/astral-sh/uv:latest
FROM ${UV_IMAGE} AS uv_binary

# Shared Debian security environment for both dependency builds and runtime.
# CVE-2026-124851: Debian backports differ between bookworm and trixie.
FROM ${PYTHON_IMAGE} AS security_base
RUN set -eu; \
    . /etc/os-release; \
    case "${ID}:${VERSION_CODENAME}" in \
        debian:bookworm) minimum='1.5.4+dfsg2-5+deb12u1' ;; \
        debian:trixie) minimum='1.5.7+dfsg-1+deb13u1' ;; \
        *) echo 'No verified libzstd1 security version for this base release' >&2; exit 1 ;; \
    esac; \
    installed="$(dpkg-query -W -f='${Version}' libzstd1)"; \
    if ! dpkg --compare-versions "$installed" ge "$minimum"; then \
        printf 'deb [signed-by=/usr/share/keyrings/debian-archive-keyring.gpg] https://security.debian.org/debian-security %s-security main\n' \
            "$VERSION_CODENAME" > /tmp/agentforge-security.list; \
        mkdir -p /tmp/agentforge-apt-lists/partial; \
        set -- -o Dir::Etc::sourcelist=/tmp/agentforge-security.list \
            -o Dir::Etc::sourceparts=- \
            -o Dir::State::lists=/tmp/agentforge-apt-lists \
            -o APT::Update::Error-Mode=any; \
        apt-get "$@" update; \
        apt-get "$@" install -y --no-install-recommends --only-upgrade --no-remove libzstd1; \
    fi; \
    installed="$(dpkg-query -W -f='${Version}' libzstd1)"; \
    dpkg --compare-versions "$installed" ge "$minimum"; \
    printf 'libzstd1 security check: %s %s\n' "$VERSION_CODENAME" "$installed"; \
    rm -rf /tmp/agentforge-security.list /tmp/agentforge-apt-lists /var/lib/apt/lists/*

# Build stage
FROM security_base AS builder

ENV PYTHONUNBUFFERED=1
ENV PYTHONDONTWRITEBYTECODE=1
WORKDIR /app

# Install uv
COPY --from=uv_binary /uv /bin/uv
ENV UV_COMPILE_BYTECODE=1
ENV UV_LINK_MODE=copy

# Install dependencies
RUN --mount=type=cache,target=/root/.cache/uv \
    --mount=type=bind,source=uv.lock,target=uv.lock \
    --mount=type=bind,source=pyproject.toml,target=pyproject.toml \
    uv sync --frozen --no-install-project --no-dev

# Copy application
COPY pyproject.toml uv.lock alembic.ini /app/
COPY app /app/app
COPY cli /app/cli
COPY alembic /app/alembic

# Install project
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev


# Runtime stage
FROM security_base AS runtime

ENV PYTHONUNBUFFERED=1
ENV PYTHONDONTWRITEBYTECODE=1
WORKDIR /app

# Copy virtual environment from builder
COPY --from=builder /app/.venv /app/.venv
COPY --from=builder /app /app

# Add venv to path
ENV PATH="/app/.venv/bin:$PATH"

# Create non-root user and writable directories
RUN adduser --disabled-password --gecos "" appuser && \
    mkdir -p /app/media /app/data /app/chroma_data /app/models_cache && \
    chown -R appuser:appuser /app
USER appuser

EXPOSE 8000

# Health check
HEALTHCHECK --interval=30s --timeout=10s --start-period=5s --retries=3 \
    CMD python -m app.services.operational_probe api

CMD ["python", "-m", "cli.commands", "server", "run", "--host", "0.0.0.0", "--port", "8000"]
