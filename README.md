# blyzk — the intelligence behind industry

blyzk lets you create AI agents that search the web, use a cloud browser and work with your apps
(Gmail, Slack, Notion, LinkedIn and more). The agents turn their answers into **live dashboard widgets**
that update on a schedule.

## Features

- **AI agents**: each with a name, avatar and instructions. Chat replies stream in, with every tool step shown.
- **Tools**: web search, a webpage reader, a calculator and the current time, with safety limits.
- **Cloud browser**: agents browse in a real browser (Browserbase). You can watch live and sign in to sites for them.
- **Connected apps**: 26 apps through Composio. Agents can read freely, but anything that changes data needs your approval first.
- **Live widgets**: an agent offers designs built from real data. You pick one, then drag, resize and restyle it on your dashboard.
- **Scheduling**: widget updates and recurring tasks are started by the `rca-jobs` worker when they are due. Nothing starts until you confirm it.
- **Usage**: token usage reports for chats, widgets, schedules and background tasks.
- **Accounts**: email and password sign-in. Admins add people in Settings → Users (roles operator, engineer and admin); there is no public sign-up.
- **First admin**: `docker compose exec rca-api python -m rca.cli create-admin --email … --name …` (the sign-in page shows it while no admin exists).

## Plant (knowledge twin)

The Plant pages show the stacking area (OP100, stackers 1 to 32) of a battery factory and let you look into one pilot
stacker (7). A Python service (`services/rca-service`) reads the plant's MQTT stream (and optionally OPC UA), keeps the time
series in TimescaleDB and tells the app which stackers run, stop or wait. A second worker, `rca-detect`, writes the stop log,
incidents (a stop of 30 s or more, stops within 2 minutes merged) and anomalies of the pilot stacker. The service is
**read-only towards the plant**: nothing is ever written to it. Until the real broker is connected, a replay of recorded data
from 19 Nov 2026 feeds it, and the pages say "Replay" in a badge.

Start the stack (Docker Desktop must be running; it needs the git-ignored CSV export in `nov 19 all signals/` for the replay):

```powershell
scripts\dev-replay.ps1          # Windows. On Linux/macOS: cd services/rca-service; make replay
docker compose up -d --build web   # the app on http://localhost:3000 (infra/env/web.env from web.env.example)
```

For development on the host instead: `docker compose stop web`, start the two containers that call the app with the override file
(`docker compose -f docker-compose.yml -f docker-compose.host-dev.yml up -d rca-api rca-jobs`), then `npm run dev`
(its settings go in `.env.local`, a copy of `.env.example`). Details: [PROJECT_SETUP.md](PROJECT_SETUP.md) (3.5).

Pages (sign in first, then use the sidebar group **Plant**):

- `/dashboard/plant`: overview with a tile per stacker, alarm reports per stacker and the top five alarms of stacker 7. A red **PRIORITY STOP** banner appears while a pilot stacker has an open incident, and "Detection paused" when `rca-detect` has been silent for 5 minutes.
- `/dashboard/plant/stackers/7`: status, active alarms, the live values of each station and the five latest incidents.
- `/dashboard/plant/incidents`: incident list (filter by status, stacker and 24 h / 7 d / 30 d). One incident page shows the timeline (PackML states, alarms, anomalies, stops), the stops and the anomalies; **Dismiss** takes a reason (1 to 500 characters) and is kept with who and when. A very long incident can hold more alarms or anomalies than the page reads (5,000 and 1,000); the page then says the timeline was cut (the newest ones are left out).
- `/dashboard/plant/alarms`: alarm journal with filters (scope, station, type, text), "Show ignored" and "Load older".
- `/dashboard/plant/trends`: live multi-tag trend chart (up to 10 tags, 15 min / 1 h / 6 h) with anomaly bands; an anomaly link from an incident opens it on the incident's fixed time window.

Reset only the plant data with the steps in the service README (stop `rca-detect` and `rca-api`, `TRUNCATE`, start them); never `docker compose down -v`, which also deletes the app data. Raw data, stops, incidents and anomalies older than `RETENTION_DAYS` (30, source time) are removed by `rca-detect` every hour.

If the app is served behind a TLS reverse proxy, the proxy must pass `X-Forwarded-Proto` and `X-Forwarded-Host` (the public scheme and host; without them the origin the browser sends, `https://…`, differs from the one Next.js sees): the Dismiss route compares the browser's `Origin` header with the site's own origin and answers 403 for any other.

Setup of the secrets, the replay, the real broker and OPC UA: [services/rca-service/README.md](services/rca-service/README.md).
Design: [docs/rca/PLAN.md](docs/rca/PLAN.md). Phase 1 results: [docs/rca/phase-1-report.md](docs/rca/phase-1-report.md). Phase 2 results: [docs/rca/phase-2-report.md](docs/rca/phase-2-report.md). Data access: FastAPI is the only database client ([docs/superpowers/plans/2026-12-08-fastapi-data-access.md](docs/superpowers/plans/2026-12-08-fastapi-data-access.md)); Phase 3 is next.

## Tech stack

| Area | Technology |
|------|------------|
| Framework | Next.js 16 (App Router, RSC), React 19, TypeScript |
| UI | Tailwind CSS 4, shadcn/ui (base-nova, @base-ui/react), lucide-react, recharts, react-grid-layout |
| Database | One PostgreSQL database (TimescaleDB in Docker); tables by Alembic. Only `rca-api` and its workers talk to it; the Next.js app has no database access |
| Auth | In-app email and password (scrypt hashes, database sessions) |
| Agents | OpenAI Agents SDK through OpenRouter (default model `anthropic/claude-sonnet-5.5`) |
| Browser | Browserbase + Stagehand 3.7.3 |
| Apps | Composio (hosted MCP) |
| Background jobs | `rca-jobs` worker (Python) in Docker Compose |
| Plant twin | Python (FastAPI, Alembic, aiomqtt, asyncua), TimescaleDB, Mosquitto, Docker Compose (`services/rca-service`) |

## Quick start

```bash
git clone <your-repo-url> ai-agentic-dashboard
cd ai-agentic-dashboard
npm install
```

Start the Docker stack, whose `web` service runs the app (fill in the env files first, see PROJECT_SETUP.md 3.1 to 3.3), and create the first admin with
`docker compose exec rca-api python -m rca.cli create-admin --email you@example.com --name "Your Name"` (it prints a
password). Then open http://localhost:3000.

To develop the app itself with `npm run dev` instead, follow PROJECT_SETUP.md 3.5 (the host-dev override file, settings in
`.env.local`, port 3000 free: stop `web` first).

For the full guide, including setup, every environment variable, deployment and troubleshooting, see
**[PROJECT_SETUP.md](PROJECT_SETUP.md)**.

## Scripts

| Command | What it does |
|---------|--------------|
| `npm run dev` | Start the dev server on port 3000 |
| `npm run build` | Production build |
| `npm run start` | Run the production build |
| `npm test` | Run the unit tests |
| `npm run db:migrate` | Create or update the database tables with Alembic (`docker compose run --rm migrate`). Tables are defined by the migrations in `services/rca-service/alembic/versions/` and queried in Python (`services/rca-service/src/rca/db/app_tables.py`) |

## Project structure

```
app/            Routes: landing, auth, dashboard (workspace), API routes
components/     UI: dashboard, widgets, schedules, apps, settings, landing, ui (shadcn)
lib/            Server logic: agent-runtime, widgets, schedules, apps, usage
hooks/          React hooks
services/       rca-service: the plant twin backend (Python, Docker)
infra/          Compose support files: database init, dev broker, OPC UA simulator, per-container env examples
proxy.ts        Route guard (Next 16's replacement for middleware)
```

[CLAUDE.md](CLAUDE.md) has the full file map, conventions and known issues.

## Documentation

- [PROJECT_SETUP.md](PROJECT_SETUP.md): step-by-step setup guide
- [PROMPTS.md](PROMPTS.md): the numbered prompts used to build this app, with what each step builds
- [CLAUDE.md](CLAUDE.md): architecture, file map, progress log (for developers and AI assistants)
