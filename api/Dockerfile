# syntax=docker/dockerfile:1.7
# Keep the tested Python 3.11.16/trixie index fixed; install OS fixes below.
FROM python:3.11-slim@sha256:e41613d42d4891e4930f79523f93f81bbc7632584ec65e36ab055f41a800b41e AS base

# uv 0.11.16 multi-platform image index, pinned by digest so the build tool
# itself cannot change underneath a release build.
COPY --from=ghcr.io/astral-sh/uv@sha256:440fd6477af86a2f1b38080c539f1672cd22acb1b1a47e321dba5158ab08864d /uv /uvx /bin/

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    UV_PROJECT_ENVIRONMENT=/opt/venv \
    UV_PYTHON_DOWNLOADS=0 \
    TIKTOKEN_CACHE_DIR=/opt/tiktoken-cache \
    PATH="/opt/venv/bin:$PATH"

# System deps: build tools for psycopg2, curl for healthchecks, tini for PID 1
# Refresh APT, PCRE2 and Zstandard; disable retries while upgrading vulnerable APT.
RUN apt-get -o Acquire::Retries=0 update && apt-get -o Acquire::Retries=0 install -y --no-install-recommends \
        apt libapt-pkg7.0 zlib1g libzstd1 \
        build-essential \
        libpcre2-8-0 \
        libpq-dev \
        curl \
        tini \
    && dpkg --compare-versions "$(dpkg-query -W -f='${Version}' apt)" ge '3.0.4' \
    && dpkg --compare-versions "$(dpkg-query -W -f='${Version}' libapt-pkg7.0)" ge '3.0.4' \
    && dpkg --compare-versions "$(dpkg-query -W -f='${Version}' zlib1g)" ge '1:1.3.dfsg+really1.3.1-1+deb13u1' \
    && dpkg --compare-versions "$(dpkg-query -W -f='${Version}' libzstd1)" ge '1.5.7+dfsg-1+deb13u1' \
    && dpkg --compare-versions "$(dpkg-query -W -f='${Version}' libpcre2-8-0)" ge '10.46-1~deb13u3' \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# Install the exact locked dependency graph first for layer caching. The second
# sync installs SCLib itself non-editably only after its source is present.
COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-dev --no-install-project
# Tokenizer ranks are a runtime data dependency, not included in the wheel.
# The locked tiktoken constructor verifies the downloaded asset's SHA-256.
RUN python -c "import tiktoken; tiktoken.get_encoding('cl100k_base')"

# GIT_SHA is the short commit hash surfaced on /version so operators
# (and the frontend Footer) can confirm what code is running. Falls
# back to "dev" for local builds; production deploys export the real
# SHA via docker-compose's args block.
ARG GIT_SHA=dev
ENV GIT_SHA=$GIT_SHA

# Copy application code. The application executes only from /opt/venv, so
# remove the system Python packaging toolchain and uv after installation. Those
# build-only package managers and their vendored dependency trees are not
# production runtime capabilities.
COPY . .
RUN uv sync --locked --no-dev --no-editable \
 && chmod +x /app/entrypoint.sh \
 && rm -rf \
      /root/.cache/uv \
      /usr/local/lib/python3.11/site-packages/pip* \
      /usr/local/lib/python3.11/site-packages/setuptools* \
      /usr/local/lib/python3.11/site-packages/wheel* \
 && rm -f /usr/local/bin/pip* /bin/uv /bin/uvx

# Drop privileges. The API has no reason to run as root — it only
# needs to read /app, write logs to stdout, and read the mounted keyless
# external-account configuration plus rotating subject token. Creating a fixed
# UID lets the host identity agent grant narrowly scoped read access.
RUN groupadd --system --gid 1001 sclib \
 && useradd  --system --uid 1001 --gid sclib --home /app sclib \
 && chown -R sclib:sclib /app
USER sclib
RUN --network=none python -c "import tiktoken; assert tiktoken.get_encoding('cl100k_base').encode('SCLib')"

EXPOSE 8000
ENTRYPOINT ["/usr/bin/tini", "--", "/app/entrypoint.sh"]
CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8000"]
