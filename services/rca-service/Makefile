# GNU make targets for Linux/macOS. On Windows run scripts/dev-replay.ps1 (same steps).
# Run from services/rca-service. Needs uv and Docker.
COMPOSE := docker compose -f ../../docker-compose.yml
SPEED ?= 10
CSV ?= ../../nov 19 all signals/_Clone__MAA_Query.csv
PARQUET := data/replay/stacking.parquet
# One secrets file per container; see docker-compose.yml.
ENV_FILES := ../../infra/env/db.env ../../infra/env/mosquitto.env ../../infra/env/migrate.env ../../infra/env/api.env ../../infra/env/jobs.env ../../infra/env/ingest.env ../../infra/env/replay.env ../../infra/env/collector.env .env
# The web app's file is optional: copied too, but REPLACE_ME in it only keeps `web` from starting.
WEB_ENV := ../../infra/env/web.env

.PHONY: up down reset-twin test test-int replay-prepare replay openapi

up:
	@for f in $(ENV_FILES) $(WEB_ENV); do test -f $$f || { cp $$f.example $$f; echo "Created $$f from $$f.example"; }; done; \
	todo=$$(grep -l '^[^#]*REPLACE_ME' $(ENV_FILES) || true); \
	if [ -n "$$todo" ]; then echo "Replace every REPLACE_ME in: $$todo (see the comments in each file), then run make up again."; exit 1; fi
	$(COMPOSE) up -d --build db mosquitto migrate rca-api ingest-mqtt rca-detect rca-jobs
	@if grep -q '^[^#]*REPLACE_ME' $(WEB_ENV); then echo "web (http://localhost:3000) not started: $(WEB_ENV) still has REPLACE_ME. Fill it in, then: docker compose up -d --build web"; else $(COMPOSE) up -d --build web; fi

down:
	$(COMPOSE) --profile replay --profile opcua down

# Empties only the plant tables (schema twin), so a replay can start from the beginning. The app tables
# (users, dashboards, agents, ...) stay. Never use `down -v` for this: it deletes the whole database volume.
# rca-detect and rca-api keep state in memory (and rca-detect would write into the empty tables), so they
# are stopped first and started again afterwards.
reset-twin:
	$(COMPOSE) stop rca-detect rca-api
	$(COMPOSE) exec -T db psql -U postgres -d blyzk -c "TRUNCATE twin.tag_points, twin.alarm_events, twin.mode_events, twin.tag_names, twin.stops, twin.incidents, twin.anomalies"
	$(COMPOSE) start rca-detect rca-api

test:
	uv run pytest tests/unit -q

test-int:
	uv run pytest -m integration -q

# Filter and time-sort the CSV export into Parquet (slow, needs the CSV on disk).
replay-prepare:
	uv run python -m rca.connectors.replay prepare --csv "$(CSV)" --out $(PARQUET)

# Prepare once, then play into the dev broker via the replay container.
replay: up
	@test -f $(PARQUET) || $(MAKE) replay-prepare
	REPLAY_SPEED=$(SPEED) $(COMPOSE) --profile replay up -d --build replay

openapi:
	uv run python -m rca.api.export_openapi
