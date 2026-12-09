# THOTH (Threat Horizon Observation & Tracking Hub): operations shortcuts.  `make help` lists targets.
SHELL := /bin/bash
COMPOSE := docker compose
APP := $(COMPOSE) run --rm --no-deps collector
-include .env
export

.DEFAULT_GOAL := help
help:  ## Show targets
	@grep -E '^[a-zA-Z_-]+:.*?## ' $(MAKEFILE_LIST) | awk -F':.*?## ' '{printf "  \033[36m%-14s\033[0m %s\n", $$1, $$2}'

env:  ## Create .env with a random database password (once)
	@test -f .env && echo ".env exists, leaving it alone" || \
	 (sed "s/^POSTGRES_PASSWORD=.*/POSTGRES_PASSWORD=$$(openssl rand -hex 24)/" .env.example > .env && chmod 600 .env && echo ".env created")

build:  ## Build the app image
	$(COMPOSE) build

PY_IMAGE := python:3.13-slim@sha256:168d3a5d10f2152f8e8d77b6843ac82c22a846cfefeef7afdf9aa630404e82a7
PIP_COMPILE := pip-compile --quiet --generate-hashes --allow-unsafe --strip-extras
lock:  ## Compile requirements*.in into hashed requirements*.txt (ARGS="--upgrade" or "--upgrade-package fastapi")
	docker run --rm -v "$$PWD":/src -w /src $(PY_IMAGE) sh -c \
	 "pip install -q --root-user-action=ignore pip-tools==7.7.0 \
	  && $(PIP_COMPILE) $(ARGS) --output-file=requirements.txt requirements.in \
	  && $(PIP_COMPILE) $(ARGS) --output-file=requirements-dev.txt requirements-dev.in"

lock-fuzz:  ## Compile fuzz/requirements.in into hashed fuzz/requirements.txt (atheris: linux/amd64 only)
	docker run --rm --platform linux/amd64 -v "$$PWD":/src -w /src/fuzz $(PY_IMAGE) sh -c \
	 "pip install -q --root-user-action=ignore pip-tools==7.7.0 \
	  && $(PIP_COMPILE) $(ARGS) --output-file=requirements.txt requirements.in"

.PHONY: fuzz lock-fuzz
FUZZ_TIME ?= 60
fuzz:  ## Run each Atheris harness for FUZZ_TIME seconds in a linux/amd64 container (emulated on Apple Silicon)
	docker run --rm --platform linux/amd64 -v "$$PWD":/src:ro -w /src $(PY_IMAGE) sh -c \
	 "pip install -q --root-user-action=ignore --require-hashes -r fuzz/requirements.txt -r requirements.txt \
	  && mkdir -p /tmp/crashes && for t in feed classify; do mkdir -p /tmp/corpus/\$$t; \
	       python fuzz/fuzz_\$$t.py /tmp/corpus/\$$t fuzz/corpus/\$$t -max_total_time=$(FUZZ_TIME) -artifact_prefix=/tmp/crashes/ || exit 1; done"

test:  ## Lint + unit tests (with statement coverage) inside the test image
	docker build --progress=plain --target test -t cybernews:test .

up:  ## Start the whole stack (detached)
	$(COMPOSE) up -d --build
	@echo "dashboard: http://127.0.0.1:$${WEB_PORT:-8787}"

down:  ## Stop the stack (data volume kept)
	$(COMPOSE) down

ps:  ## Service status and health
	$(COMPOSE) ps

logs:  ## Follow logs (S=service to filter)
	$(COMPOSE) logs -f --tail=100 $(S)

migrate:  ## Apply database migrations
	$(COMPOSE) run --rm migrate

collect:  ## Run one collection now (ARGS="--country TW")
	$(APP) python -m cybernews collect $(ARGS)

backfill:  ## History via Google News date search (ARGS="--days 90 --country DE"); hours for all sources
	$(APP) python -m cybernews backfill $(ARGS)

check:  ## Test sources without storing (ARGS="tw-ithome" or "--country JP")
	$(APP) python -m cybernews check $(ARGS)

reclassify:  ## Re-apply keywords to stored articles
	$(APP) python -m cybernews reclassify

stats:  ## 7-day summary
	$(APP) python -m cybernews stats

psql:  ## Open psql in the database container
	$(COMPOSE) exec postgres psql -U $(POSTGRES_USER) -d $(POSTGRES_DB)

redis-cli:  ## Open redis-cli
	$(COMPOSE) exec redis redis-cli

health:  ## Readiness + metrics through nginx
	@curl -fsS http://127.0.0.1:$${WEB_PORT:-8787}/readyz && echo && curl -fsS http://127.0.0.1:$${WEB_PORT:-8787}/metrics

backup:  ## pg_dump to backups/ (keeps the newest 14)
	./scripts/backup.sh

restore:  ## Restore a dump: make restore FILE=backups/x.dump
	./scripts/restore.sh $(FILE)

clean:  ## Stop and DELETE all data (asks first)
	@read -p "Delete the database volume? [y/N] " a; [ "$$a" = y ] && $(COMPOSE) down -v || echo aborted

monitoring:  ## Start the stack + Prometheus/Grafana (http://127.0.0.1:3001)
	$(COMPOSE) --profile monitoring up -d --build
	@echo "grafana: http://127.0.0.1:$${GRAFANA_PORT:-3001}  (admin / GRAFANA_ADMIN_PASSWORD in .env)"

public:  ## On a server: start with Caddy HTTPS for DOMAIN (set DOMAIN in .env)
	$(COMPOSE) --profile public up -d --build

validate:  ## Validate compose, nginx, Caddy and Prometheus configs
	$(COMPOSE) --profile monitoring --profile public config --quiet && echo "compose ok"
	docker run --rm --add-host api:127.0.0.1 \
	  -v "$$PWD/deploy/nginx/default.conf:/etc/nginx/conf.d/default.conf:ro" \
	  -v "$$PWD/deploy/nginx/security-headers.inc:/etc/nginx/snippets/security-headers.inc:ro" \
	  nginxinc/nginx-unprivileged:1.27-alpine nginx -t
	docker run --rm -e DOMAIN=localhost -v "$$PWD/deploy/caddy/Caddyfile:/etc/caddy/Caddyfile:ro" \
	  caddy:2.10-alpine caddy validate --config /etc/caddy/Caddyfile --adapter caddyfile
	docker run --rm --entrypoint promtool -v "$$PWD/deploy/prometheus:/etc/prometheus:ro" \
	  prom/prometheus:v3.5.0 check config /etc/prometheus/prometheus.yml
