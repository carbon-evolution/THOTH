# syntax=docker/dockerfile:1.7
# One image runs the API, the collector and one-off CLI tasks (migrate, check, ...).

ARG PYTHON_VERSION=3.13

# ---------- build: resolve wheels into a virtualenv ----------
FROM python:${PYTHON_VERSION}-slim AS build
ENV PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1
WORKDIR /build
COPY requirements.txt requirements.lock* ./
RUN python -m venv /venv \
 && if [ -f requirements.lock ]; then /venv/bin/pip install -r requirements.lock; \
    else /venv/bin/pip install -r requirements.txt; fi

# ---------- test: unit tests run during CI builds (docker build --target test) ----------
FROM build AS test
COPY requirements-dev.txt ./
RUN /venv/bin/pip install -r requirements-dev.txt
WORKDIR /app
COPY . .
RUN /venv/bin/ruff check cybernews tests && /venv/bin/pytest -q tests

# ---------- runtime ----------
FROM python:${PYTHON_VERSION}-slim AS runtime
ARG VERSION=dev
LABEL org.opencontainers.image.title="cybernews" \
      org.opencontainers.image.description="Cyber News Observatory: collector + API" \
      org.opencontainers.image.version="${VERSION}"
ENV PATH="/venv/bin:$PATH" \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    APP_VERSION=${VERSION}
RUN groupadd --system --gid 10001 app && useradd --system --uid 10001 --gid app --no-create-home app
COPY --from=build /venv /venv
WORKDIR /app
COPY --chown=app:app cybernews ./cybernews
COPY --chown=app:app config ./config
COPY --chown=app:app migrations ./migrations
COPY --chown=app:app web ./web
USER app
EXPOSE 8000
CMD ["uvicorn", "cybernews.api:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "2", "--timeout-worker-healthcheck", "30", "--proxy-headers", "--forwarded-allow-ips", "*"]
