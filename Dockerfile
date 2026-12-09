# syntax=docker/dockerfile:1.7
# One image runs the API, the collector and one-off CLI tasks (migrate, check, ...).

# ---------- build: resolve wheels into a virtualenv ----------
FROM python:3.13-slim@sha256:168d3a5d10f2152f8e8d77b6843ac82c22a846cfefeef7afdf9aa630404e82a7 AS build
ENV PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1
WORKDIR /build
# requirements*.txt are compiled from requirements*.in by `make lock` (pip-compile --generate-hashes):
# every package, transitive ones included, is pinned to an exact version and its sha256 hashes.
COPY requirements.txt ./
RUN python -m venv /venv \
 && /venv/bin/pip install --require-hashes --no-deps -r requirements.txt

# ---------- test: unit tests run during CI builds (docker build --target test) ----------
FROM build AS test
COPY requirements-dev.txt ./
RUN /venv/bin/pip install --require-hashes --no-deps -r requirements-dev.txt
WORKDIR /app
COPY . .
# Statement coverage of cybernews/ is printed on every build (CI included); no threshold is enforced yet.
RUN /venv/bin/ruff check cybernews tests fuzz \
 && /venv/bin/pytest -q tests --cov=cybernews --cov-report=term

# ---------- venv: the build venv without pip (not needed at runtime; it vendors its own urllib3, msgpack...) ----------
FROM build AS venv
RUN rm -rf /venv/lib/python*/site-packages/pip /venv/lib/python*/site-packages/pip-*.dist-info /venv/bin/pip*

# ---------- runtime ----------
FROM python:3.13-slim@sha256:168d3a5d10f2152f8e8d77b6843ac82c22a846cfefeef7afdf9aa630404e82a7 AS runtime
ARG VERSION=dev
LABEL org.opencontainers.image.title="cybernews" \
      org.opencontainers.image.description="Cyber News Observatory: collector + API" \
      org.opencontainers.image.version="${VERSION}"
ENV PATH="/venv/bin:$PATH" \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    APP_VERSION=${VERSION}
# Debian security updates newer than the base image; drop the interpreter's own pip too.
RUN apt-get update && apt-get upgrade -y --no-install-recommends && rm -rf /var/lib/apt/lists/* \
 && rm -rf /usr/local/lib/python*/site-packages/pip /usr/local/lib/python*/site-packages/pip-*.dist-info /usr/local/bin/pip*
RUN groupadd --system --gid 10001 app && useradd --system --uid 10001 --gid app --no-create-home app
COPY --from=venv /venv /venv
WORKDIR /app
COPY --chown=app:app cybernews ./cybernews
COPY --chown=app:app config ./config
COPY --chown=app:app migrations ./migrations
COPY --chown=app:app web ./web
USER app
EXPOSE 8000
CMD ["uvicorn", "cybernews.api:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "2", "--timeout-worker-healthcheck", "30", "--proxy-headers", "--forwarded-allow-ips", "*"]
