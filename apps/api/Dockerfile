# One image for every backend process: api, and later worker, migrate, digest.
# Base images are pinned by digest, so a rebuild gets the same bytes; Dependabot
# (phase A9) will propose updates.

# --- build: install the locked dependencies into a virtual environment --------
FROM python:3.14-slim-trixie@sha256:f184ac0582d6fbb935f7398493e0e2dc0a378afb0ee0ce9fe9cf42529e419f76 AS build

COPY --from=ghcr.io/astral-sh/uv:0.13.15@sha256:9e1afff0fa28872489c48436636abdb8b81f1a7cb4ad2052e73cb28b834f0027 /uv /usr/local/bin/uv

# Compile to bytecode at build time: at run time the filesystem is read-only.
# Copy files instead of hard-linking from uv's cache, which is not in the image.
ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never

WORKDIR /app

# Dependencies first, the code second: a code change then reuses the cached
# dependency layer.
COPY pyproject.toml uv.lock README.md ./
RUN uv sync --frozen --no-dev --no-install-project

COPY src ./src
RUN uv sync --frozen --no-dev --no-editable

# --- runtime: only the virtual environment, no uv, no build tools -------------
FROM python:3.14-slim-trixie@sha256:f184ac0582d6fbb935f7398493e0e2dc0a378afb0ee0ce9fe9cf42529e419f76

# A fixed UID/GID (10001), as the platform's securityContext expects; no shell
# login and no home directory are needed.
RUN groupadd --system --gid 10001 app \
    && useradd --system --uid 10001 --gid 10001 --no-create-home --shell /usr/sbin/nologin app

COPY --from=build --chown=root:root /app/.venv /app/.venv

# PYTHONDONTWRITEBYTECODE: the root filesystem is read-only, .pyc files could not
# be written anyway. PYTHONUNBUFFERED: log lines reach stdout at once.
ENV PATH="/app/.venv/bin:$PATH" \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

USER 10001:10001
EXPOSE 8080

ENTRYPOINT ["feedback-insights"]
CMD ["api"]
