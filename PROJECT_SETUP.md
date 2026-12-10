# Project Setup Guide — blyzk

This guide gets blyzk running on your machine with Docker Compose. There is no browser setup wizard: you fill in the
environment files, start the stack and create the first admin from the command line.

How it fits together: the Next.js app (`web`) has **no database login**. Every read and write goes through the FastAPI
service (`rca-api`), which is the only program that talks to Postgres, together with its workers. You never configure a
database URL for the web app.

| Service | What it does |
|---------|--------------|
| `web` | The Next.js app on http://localhost:3000. Talks only to `rca-api` |
| `rca-api` | FastAPI on `127.0.0.1:8080`: all app and plant data, sign-in, permissions |
| `rca-jobs` | Worker: starts due widget updates, schedules and background tasks by calling the web app's run route |
| `db` | TimescaleDB (Postgres 17), one database `blyzk`, volume `blyzk-db` |
| `mosquitto` | Dev MQTT broker |
| `migrate` | One-shot Alembic migrations as the owner role; runs on every start |
| `ingest-mqtt`, `rca-detect` | Plant workers (time series, stops, incidents, anomalies) |
| `replay`, `opcua-sim`, `collector-opcua` | Optional profiles (CSV replay, OPC UA simulator) |

---

## 1. Requirements

| Tool | Version | Notes |
|------|---------|-------|
| Docker Desktop (or Docker Engine with Compose v2) | current | Must be running before any `docker compose` command |
| Node.js | **22.18 or newer** | Only for `npm run dev`, `npm test` and `npm run rca:types`. `npm test` runs `.ts` files directly, which needs Node's built-in type stripping (22.18+, 23.6+). Stagehand 3.7.3 needs ≥ 20.19 |
| npm | 10+ | Comes with Node |
| [uv](https://docs.astral.sh/uv/) | current | Only to run the Python tests or the OpenAPI export on the host |
| Git | any | |

Accounts you'll need:

| Service | Needed for | Required? |
|---------|-----------|-----------|
| [OpenRouter](https://openrouter.ai) | Agents, web search, cloud browser | **Yes** |
| [Browserbase](https://browserbase.com) | Cloud browser tools | Optional |
| [Composio](https://composio.dev) | Connected apps (Gmail, Slack, …) | Optional |

The app still runs without the optional keys. The features that need them are just turned off.

---

## 2. Install

```bash
git clone <your-repo-url> ai-agentic-dashboard
cd ai-agentic-dashboard
npm install
```

---

## 3. Setup

### 3.1 Create the environment files

Every container gets its own secrets file in `infra/env/`, so no container sees a secret it does not need. All of them
are git-ignored; only the `*.example` files are in git. Never commit real values.

On Windows `scripts\dev-replay.ps1` (on Linux/macOS `make up` in `services/rca-service`) copies every missing
`*.example` for you and stops while any file still contains `REPLACE_ME`. Or copy them yourself:

```bash
cp infra/env/db.env.example infra/env/db.env          # same for mosquitto, migrate, api, jobs, ingest, replay, collector, web
cp services/rca-service/.env.example services/rca-service/.env
```

| File | Holds | Seen by |
|------|-------|---------|
| `infra/env/db.env` | `POSTGRES_PASSWORD`, `BLYZK_OWNER_PASSWORD`, `BLYZK_API_PASSWORD` | `db` |
| `infra/env/migrate.env` | `BLYZK_OWNER_PASSWORD` | `migrate` |
| `infra/env/api.env` | `BLYZK_API_PASSWORD`, the one database login of the backend programs | `rca-api`, `rca-jobs`, `rca-detect`, `ingest-mqtt`, `collector-opcua`, `replay` |
| `infra/env/jobs.env` | `JOBS_SIGNING_SECRET` and optional `JOBS_TIMEOUT_SECONDS`, `JOBS_POLL_SECONDS`, `JOBS_MAX_RUNNING` | `rca-api`, `rca-jobs`, `web` |
| `infra/env/web.env` | `OPENROUTER_API_KEY`, `OPENROUTER_MODEL`, `AGENT_SECRETS_KEY`, `BROWSERBASE_API_KEY`, `COMPOSIO_API_KEY` | `web` |
| `infra/env/mosquitto.env`, `ingest.env`, `replay.env`, `collector.env` | Broker and plant source logins | their own container |
| `services/rca-service/.env` | Non-secret settings, `RCA_SHARED_SECRET` (signs stream and run tokens; the web app never holds it), `BUS_*`, `RETENTION_DAYS` | the Python services |

The same value must appear where the files list the same name (for example `BLYZK_API_PASSWORD` in `db.env` and
`api.env`); the comments in each example file say which. Generate a secret with
`python -c "import secrets; print(secrets.token_urlsafe(32))"`. Details for every file:
[services/rca-service/README.md](services/rca-service/README.md).

`.env.local` (a copy of `.env.example`) is the one file for `npm run dev` on the host (section 3.5); the repo-root `.env` is
for Compose, for shell-style variables such as `NEXT_PUBLIC_APP_URL` and `REPLAY_SPEED` (`next dev` loads it too, but
`.env.local` wins). The web app needs no
database URL anywhere.

### 3.2 Add the AI keys and app secret

```bash
# Generate the key that seals approval tokens (on Windows without openssl, use the Python line)
openssl rand -base64 32
python -c "import base64, os; print(base64.b64encode(os.urandom(32)).decode())"
```

Put it in `AGENT_SECRETS_KEY` in `infra/env/web.env`, then add `OPENROUTER_API_KEY` and any optional keys.

### 3.3 Start the stack

From the repository root (Windows):

```powershell
scripts\dev-replay.ps1
```

On Linux/macOS: `cd services/rca-service && make replay`. Both start `db`, `mosquitto`, `migrate`, `rca-api`,
`ingest-mqtt`, `rca-detect`, `rca-jobs` and `web` (`web` only once `infra/env/web.env` has no `REPLACE_ME`) and then the
CSV replay of the plant data. The `migrate` service creates or upgrades the tables on every start: Alembic (in
`services/rca-service`) is the only migration tool. Run it alone with `npm run db:migrate`
(`docker compose run --rm migrate`).

To start only the app and what it needs: `docker compose up -d --build web` (Compose starts `rca-api`, its migrations and
the broker first; `rca-jobs` and the plant workers are separate services).

**The plant data (`replay` profile).** The `replay` service feeds the recorded CSV export (folder `nov 19 all signals`)
into the broker so the plant pages have incidents to show. It only starts when you ask for its profile, and `scripts\dev-replay.ps1`
does exactly that after the rest is up. By hand:

```bash
docker compose --profile replay up -d replay        # add --build the first time or after a code change
```

`REPLAY_SPEED` (default `10`, in the repo-root `.env` or the shell) is how many times faster than real time the data plays;
`scripts\dev-replay.ps1 -Speed 20` sets it for one run. At speed 10 the whole export takes about 50 minutes, and incidents
appear as the replay reaches them. The first run also converts the CSV to a parquet file first, which takes a moment.

**First build.** The first `docker compose up -d --build` pulls the base images (TimescaleDB, Mosquitto, Python, Node) and
builds the Python and web images, including `npm ci` and `npm run build` for the web image: expect roughly ten minutes on a
fresh machine. Later builds reuse Docker's cache and take a minute or two.

Never run `docker compose down -v` on a stack you use: the volume `blyzk-db` holds all app data (users, dashboards,
agents, widgets) as well as the plant data.

### 3.4 Create the first admin

```bash
docker compose exec rca-api python -m rca.cli create-admin --email you@example.com --name "Your Name"
```

It prints a generated password; pass `--password` to choose one. If the email already has an account, it asks
(`y/N`, `--yes` skips) whether to make that account an admin: it also sets the new password, re-enables the account if it
was disabled, clears any lockout and signs it out everywhere. The sign-in page shows this command while no admin exists.
Admins add everyone else in **Settings → Users**. Those people are forced to change the temporary password on their first
sign-in; the admin created on the command line is not.
Roles are `operator`, `engineer` and `admin`.

### 3.5 Open the app

**In Docker (the `web` service).** It listens on http://localhost:3000 and finds the API at `http://rca-api:8080` by
itself; `rca-api` and `rca-jobs` hand background tasks to `http://web:3000`. After editing `infra/env/web.env` or
`jobs.env`: `docker compose up -d --build web`. `NEXT_PUBLIC_APP_URL` is a build argument (default
`http://localhost:3000`; set it in the shell or in the repo-root `.env` (read by Compose) before building for another public URL). Always open
the app on that same host (`localhost`, not `127.0.0.1`): the session cookie belongs to one host, and the connected-apps
return URL is built from it. The cookie is marked `Secure`, so use a browser that accepts it over `http://localhost`
(Chrome, Edge, Firefox), not Safari.

**On the host (development).** Stop `web`, point the two containers that call the app at the host with the override file
`docker-compose.host-dev.yml` and start the dev server:

```powershell
docker compose stop web
docker compose -f docker-compose.yml -f docker-compose.host-dev.yml up -d rca-api rca-jobs
npm run dev
```

Put every setting of the dev server in `.env.local` (`cp .env.example .env.local`): `NEXT_PUBLIC_APP_URL`, `RCA_API_URL` (the dev server calls `http://127.0.0.1:8080`),
`RCA_WS_PUBLIC_URL`, `JOBS_SIGNING_SECRET` (the same value as in `infra/env/jobs.env`), `OPENROUTER_API_KEY`,
`AGENT_SECRETS_KEY` and the optional keys. Use the override file only for this (it also keeps `web` from starting on
port 3000; don't name `web` in a command that uses it, which would start it anyway). Back to the container: stop `npm run dev` and run `docker compose up -d rca-api rca-jobs web` (without the
file, which recreates the two with `http://web:3000`).

Open http://localhost:3000, sign in and create your first dashboard.

---

## 4. Environment variables of the web app

The web app (container or `npm run dev`) reads only these. None of them is a database URL.

| Variable | Required | Description |
|----------|:--------:|-------------|
| `RCA_API_URL` | ✅ | Where the server calls `rca-api`. The `web` container gets `http://rca-api:8080` from Compose; `.env.local` for `npm run dev` |
| `RCA_WS_PUBLIC_URL` | ✅ | WebSocket URL the browser opens for the live plant stream (read at request time) |
| `NEXT_PUBLIC_APP_URL` | ✅ | The app's public URL (`http://localhost:3000` in dev). Build argument for the container |
| `AGENT_SECRETS_KEY` | ✅ | 32 bytes, base64. Seals the approval cards that connected apps show; without it agents can't ask to change anything |
| `OPENROUTER_API_KEY` | ✅ | Agents, web search and the cloud browser |
| `OPENROUTER_MODEL` | — | OpenRouter model slug. Defaults to `anthropic/claude-sonnet-5.5` |
| `BROWSERBASE_API_KEY` | — | Turns on the cloud browser tools |
| `COMPOSIO_API_KEY` | — | Turns on connected apps. Must be a **project key (`ak_…`)**, not a consumer key (`ck_…`) |
| `JOBS_SIGNING_SECRET` | ✅ | Signs the calls from `rca-jobs` / `rca-api` to the run route (≥ 32 characters). `infra/env/jobs.env` for Docker, `.env.local` for `npm run dev` |
| `JOBS_TIMEOUT_SECONDS` | — | Optional run time limit in seconds. Defaults to 300, maximum 1800. Must equal the value in `infra/env/jobs.env` |

`JOBS_TARGET_URL` (where `rca-api` and `rca-jobs` find the web app) is set by `docker-compose.yml` to `http://web:3000`
and by `docker-compose.host-dev.yml` to `http://host.docker.internal:3000`. Never set it in `.env` or the shell.

---

## 5. Optional features

### Cloud browser (Browserbase)
Add `BROWSERBASE_API_KEY`. Agents then get browser tools, and the agent panel shows a live view. To sign the
agent in to a site, use **Sign in** on the browser card. Logins are saved per agent.

### Connected apps (Composio)
1. Create a project in the Composio developer dashboard and copy its **project API key** (`ak_…`).
2. Set `COMPOSIO_API_KEY`.
3. Open **Apps** in the sidebar and connect an app. Agents can read from it right away. Sending, posting or
   changing anything shows an approval card first.

### Scheduled widget updates and tasks (`rca-jobs`)
The `rca-jobs` worker starts due widget updates, schedules and background tasks by calling the web app's run route,
signed with `JOBS_SIGNING_SECRET`. It reaches the `web` container at `http://web:3000`, or the dev server on the host
through `docker-compose.host-dev.yml` (see 3.5). No tunnel is needed.

### A different model
Set `OPENROUTER_MODEL` to any OpenRouter slug, for example `openai/gpt-5.4`. Agents, web search and the cloud browser all use that model.

---

## 6. Deploying to production

Use the [Nginx Compose override](docker-compose.nginx.yml) on the deployment host (Docker Compose 2.24.4 or newer).
Nginx is the only service with published host ports (`80` and `443`). It redirects HTTP to HTTPS, proxies Next.js
including streamed chat, and forwards only the `/v1/stream` WebSocket to FastAPI. Browser REST requests still go
through Next.js. The signed job receiver is only reachable inside Compose.

### Test the same Nginx setup on a laptop

Set these in the repo-root `.env` to keep the edge reachable only from this machine:

```dotenv
BLYZK_HOSTNAME=localhost
BLYZK_BIND_ADDRESS=127.0.0.1
COMPOSE_PATH_SEPARATOR=|
COMPOSE_FILE=docker-compose.yml|docker-compose.nginx.yml
```

Provide a certificate for `localhost` at the paths below. For example, with `mkcert` installed, run `mkcert -install`
to trust its local CA, then `mkcert -cert-file infra/nginx/tls/fullchain.pem -key-file infra/nginx/tls/privkey.pem localhost`
after creating `infra/nginx/tls/`. No public DNS or public CA is needed.

`COMPOSE_FILE` selects the two files automatically. Start the whole stack from one terminal and open
`https://localhost`:

```sh
docker compose up -d --build
```

To play the plant CSV, run `docker compose --profile replay up -d --build replay`. The `dev-replay` script's printed
URLs assume the plain development stack. To switch back to that stack, remove the two `COMPOSE_*` lines.

### Deploy on a network host

1. Configure the service env files from section 3.1 with production values. Set `BLYZK_HOSTNAME` in the repo-root
   `.env` to the installation's lowercase DNS hostname, e.g. `BLYZK_HOSTNAME=dashboard.example.com`, with no scheme
   or port, and point that DNS name at the host. The override derives `NEXT_PUBLIC_APP_URL` (build-time),
   `RCA_WS_PUBLIC_URL` and `RCA_ALLOWED_ORIGINS` from it. Remove the laptop's `BLYZK_BIND_ADDRESS` setting to publish
   on all host interfaces, or set it to the address of the intended network interface. Leave the host-dev override out.
2. Obtain a TLS certificate valid for that hostname (public CA or a CA your users' browsers trust). Place the PEM
   certificate chain and matching private key in `infra/nginx/tls/fullchain.pem` and `infra/nginx/tls/privkey.pem`.
   Use actual files, not symlinks to paths outside that directory. The directory is git-ignored and mounted
   read-only. This stack does not issue or renew certificates.
3. Validate the edge config and start the stack. The `migrate` service applies both Alembic branches as `blyzk_owner`.

   ```sh
   docker compose -f docker-compose.yml -f docker-compose.nginx.yml run --rm --no-deps nginx nginx -t
   docker compose -f docker-compose.yml -f docker-compose.nginx.yml up -d --build
   ```

4. Create the first admin as in section 3.4, using both Compose files on the `exec` command. Open the dashboard
   at `https://dashboard.example.com` (substitute your hostname) and verify that the signed-in Plant page opens
   `wss://dashboard.example.com/v1/stream` with status `101` in the browser's Network tab. An HTTPS request to
   `/v1/health` or `/api/jobs/agent-tasks` on the same host should return `404`.

For certificate renewal, replace both PEM files in the mounted directory, then run `nginx -t` and reload:

```sh
docker compose -f docker-compose.yml -f docker-compose.nginx.yml exec nginx nginx -t
docker compose -f docker-compose.yml -f docker-compose.nginx.yml exec nginx nginx -s reload
```

Keep both `-f` flags on subsequent Compose commands for this installation, including after updates; plain
`docker compose up` reapplies the development ports. If the hostname changes, update DNS and TLS and rerun
`up -d --build` with both files so the web build uses the new public URL.

---

## 7. Troubleshooting

| Problem | Fix |
|---------|-----|
| Home page says the copy isn't set up | `RCA_API_URL` is missing (`.env.local` for `npm run dev`, restart it after editing). In Docker check `docker compose ps web` |
| "The service isn't reachable. Try again." | `rca-api` is not running or not healthy: `docker compose ps rca-api`, `docker compose logs rca-api` |
| Can't sign in | Ask an admin to reset your password in **Settings → Users**. After 5 wrong passwords an account is locked for 15 minutes. No admin yet? Run `docker compose exec rca-api python -m rca.cli create-admin --email … --name …` |
| `web` didn't start with `scripts\dev-replay.ps1` | `infra/env/web.env` still has `REPLACE_ME`. Fill it in, then `docker compose up -d --build web` |
| Apps page says "not set up" | `COMPOSIO_API_KEY` is missing or is a `ck_` consumer key. Use an `ak_` project key |
| No browser tools in chat | `BROWSERBASE_API_KEY` isn't set, or `OPENROUTER_API_KEY` is missing |
| Widgets or tasks don't run on their own | `rca-jobs` is not running, or cannot reach the web app: with `npm run dev` on the host, start `rca-api` and `rca-jobs` with `docker-compose.host-dev.yml` (see 3.5); with the `web` container check `docker compose logs rca-jobs` and that `JOBS_SIGNING_SECRET` is the same in `infra/env/jobs.env` and `.env.local` |
| `npm run lint` fails | Next 16 removed `next lint`. Run `npx eslint .` instead |
| Stagehand warns about Node version | Upgrade to Node 22.18 or newer |

---

## 8. Next steps

- [README.md](README.md): overview and features
- [services/rca-service/README.md](services/rca-service/README.md): the Python services, env files, replay and OPC UA
- [PROMPTS.md](PROMPTS.md): how the app was built, step by step (historical)
- [CLAUDE.md](CLAUDE.md): file map, conventions and known issues
