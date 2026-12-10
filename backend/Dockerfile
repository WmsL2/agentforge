
# Defaults retain development/CI compatibility; production supplies explicit refs.
ARG PYTHON_IMAGE=python:3.12-slim
ARG UV_IMAGE=ghcr.io/astral-sh/uv:latest
FROM ${UV_IMAGE} AS uv_binary

# Shared Debian security environment for both dependency builds and runtime.
# Debian security floors: glibc, libzstd1 and the trixie OpenSSL package group.
FROM ${PYTHON_IMAGE} AS security_base
RUN set -eu; \
    . /etc/os-release; \
    openssl_packages=''; \
    case "${ID}:${VERSION_CODENAME}" in \
        debian:bookworm) \
            glibc_minimum='2.36-9+deb12u15'; \
            zstd_minimum='1.5.4+dfsg2-5+deb12u1'; \
            printf 'OpenSSL target CVEs: not applicable to Debian bookworm\n' ;; \
        debian:trixie) \
            glibc_minimum='2.41-12+deb13u6'; \
            zstd_minimum='1.5.7+dfsg-1+deb13u1'; \
            openssl_minimum='3.5.10-1~deb13u1'; \
            openssl_packages='libssl3t64 openssl openssl-provider-legacy' ;; \
        *) echo 'No verified security package contract for this base release' >&2; exit 1 ;; \
    esac; \
    package_minimum() { \
        case "$1" in \
            libc6|libc-bin) printf '%s\n' "$glibc_minimum" ;; \
            libzstd1) printf '%s\n' "$zstd_minimum" ;; \
            *) printf '%s\n' "$openssl_minimum" ;; \
        esac; \
    }; \
    query_package() { \
        awk -F '|' -v name="$1" '\
            NF != 3 || $1 == "" { malformed=1 } \
            $1 == name { count++; state=$2; version=$3 } \
            END { \
                if (malformed) exit 1; \
                if (count == 0) print "absent"; \
                else if (count != 1 || state != "install ok installed" || version == "" || version == "absent") exit 1; \
                else print version \
            }' /tmp/agentforge-packages; \
    }; \
    dpkg-query -W -f='${Package}|${Status}|${Version}\n' > /tmp/agentforge-packages || exit 1; \
    : > /tmp/agentforge-original-packages; \
    set --; \
    for package in libc6 libc-bin libzstd1 $openssl_packages; do \
        installed="$(query_package "$package")" || exit 1; \
        if [ "$installed" = absent ]; then \
            case "$package" in libc6|libc-bin|libzstd1) exit 1 ;; esac; \
            printf 'security package absent: %s %s\n' "$VERSION_CODENAME" "$package"; \
            continue; \
        fi; \
        dpkg --validate-version "$installed" || exit 1; \
        printf 'security package installed: %s %s %s\n' "$VERSION_CODENAME" "$package" "$installed"; \
        printf '%s|%s\n' "$package" "$installed" >> /tmp/agentforge-original-packages; \
        minimum="$(package_minimum "$package")"; \
        if dpkg --compare-versions "$installed" ge "$minimum"; then :; \
        else \
            comparison_status=$?; \
            [ "$comparison_status" -eq 1 ] || exit "$comparison_status"; \
            set -- "$@" "$package"; \
        fi; \
    done; \
    if [ "$#" -gt 0 ]; then \
        printf 'deb [signed-by=/usr/share/keyrings/debian-archive-keyring.gpg] https://security.debian.org/debian-security %s-security main\n' \
            "$VERSION_CODENAME" > /tmp/agentforge-security.list; \
        mkdir -p /tmp/agentforge-apt-lists/partial; \
        apt-get -o Dir::Etc::sourcelist=/tmp/agentforge-security.list \
            -o Dir::Etc::sourceparts=- \
            -o Dir::State::lists=/tmp/agentforge-apt-lists \
            -o APT::Update::Error-Mode=any update || exit 1; \
        apt-get -o Dir::Etc::sourcelist=/tmp/agentforge-security.list \
            -o Dir::Etc::sourceparts=- \
            -o Dir::State::lists=/tmp/agentforge-apt-lists \
            -o APT::Update::Error-Mode=any \
            install -y --no-install-recommends --only-upgrade --no-remove "$@" || exit 1; \
    fi; \
    dpkg-query -W -f='${Package}|${Status}|${Version}\n' > /tmp/agentforge-packages || exit 1; \
    for package in libc6 libc-bin libzstd1 $openssl_packages; do \
        previous="$(awk -F '|' -v name="$package" '$1 == name { print $2 }' /tmp/agentforge-original-packages)" || exit 1; \
        installed="$(query_package "$package")" || exit 1; \
        if [ "$installed" = absent ]; then \
            case "$package" in libc6|libc-bin|libzstd1) exit 1 ;; esac; \
            [ -z "$previous" ] || exit 1; \
            printf 'security package final absent: %s %s\n' "$VERSION_CODENAME" "$package"; \
            continue; \
        fi; \
        dpkg --validate-version "$installed" || exit 1; \
        minimum="$(package_minimum "$package")"; \
        dpkg --compare-versions "$installed" ge "$minimum" || exit 1; \
        if [ -n "$previous" ]; then dpkg --compare-versions "$installed" ge "$previous" || exit 1; fi; \
        printf 'security package verified: %s %s %s\n' "$VERSION_CODENAME" "$package" "$installed"; \
    done; \
    rm -rf /tmp/agentforge-packages /tmp/agentforge-original-packages \
        /tmp/agentforge-security.list /tmp/agentforge-apt-lists /var/lib/apt/lists/*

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
