# GNU make targets for Linux/macOS. On Windows run scripts/dev-replay.ps1 (same steps).
# Run from services/rca-service. Needs uv and Docker.
COMPOSE := docker compose -f ../../docker-compose.yml
SPEED ?= 10
CSV ?= ../../nov 19 all signals/_Clone__MAA_Query.csv
PARQUET := data/replay/stacking.parquet

.PHONY: up down test test-int replay-prepare replay openapi

up:
	@test -f .env || { cp .env.example .env; echo "Created .env from .env.example. Replace every REPLACE_ME, then run make up again."; exit 1; }
	$(COMPOSE) up -d --build db mosquitto migrate rca-api ingest-mqtt

down:
	$(COMPOSE) --profile replay --profile opcua down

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
