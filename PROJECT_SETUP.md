# Project Setup Guide — blyzk

This guide gets blyzk running on your machine. You can use the **setup wizard** (easiest) or set it up
**manually**.

---

## 1. Requirements

| Tool | Version | Notes |
|------|---------|-------|
| Node.js | **22.18 or newer** | `npm run create-admin` and `npm test` run `.ts` files directly, which needs Node's built-in type stripping (22.18+, 23.6+). Stagehand 3.7.3 needs ≥ 20.19 |
| npm | 10+ | Comes with Node |
| Git | any | |

Accounts you'll need:

| Service | Needed for | Required? |
|---------|-----------|-----------|
| [CloudHike.dev](https://cloudhike.dev) | Postgres database, background jobs | **Yes** |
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

## 3. Option A: setup wizard (recommended)

```bash
npm run dev
```

Open **http://localhost:3000**. While the app isn't configured, the home page shows the setup wizard. It only
works in development on localhost. You can reopen it later at `/setup`.

1. **Connect CloudHike.dev.** Paste a workspace API key (CloudHike → Settings → API & apps). One-click
   connect also works if a developer app is configured (see `CLOUDHIKE_CLIENT_ID` below).
2. **Project and services.** Pick or create a project. The wizard deploys Postgres and (optionally)
   Jobs, waits until they're ready, writes their values into `.env.local` and creates the database tables.
3. **API keys.** Enter your OpenRouter key (required) and, if you have them, Browserbase and Composio keys. The model defaults to `anthropic/claude-sonnet-5.5`; set another OpenRouter slug if you want a different one.
4. **Create the first admin.** Enter a name, email and password for the admin account. Then sign in and create
   your first dashboard. Anyone else is added by an admin in **Settings → Users**; there is no public sign-up.

When it finishes, restart `npm run dev` so every part of the app picks up the new `.env.local`.

---

## 4. Option B: manual setup

### 4.1 Create the environment files

```bash
cp .env.example .env.local
```

Keep `NEXT_PUBLIC_APP_URL=http://localhost:3000` in `.env`, and put every secret in `.env.local`.
Both files are git-ignored. Never commit them.

### 4.2 Create the CloudHike.dev project

1. In the CloudHike dashboard, create a project and deploy **Postgres** (plus **Jobs** if you
   want scheduled updates and background tasks).
2. Copy the project's environment values into `.env.local`: `DATABASE_URL` and, for Jobs,
   `JOBS_API_URL` and `JOBS_API_KEY`. (Optional `DIRECT_URL`: a non-pooled URL that the wizard and migrations
   prefer over `DATABASE_URL`.)

> **On a laptop with Docker instead of CloudHike Postgres:** start the local stack
> (`scripts\dev-replay.ps1`, see [services/rca-service/README.md](services/rca-service/README.md)) and set
> `DATABASE_URL=postgresql://blyzk_api:<BLYZK_API_PASSWORD from infra/env/api.env>@127.0.0.1:5432/blyzk`.
> The stack's `migrate` service has then already created the tables.

### 4.3 Add the AI keys and app secret

```bash
# Generate the key that seals approval tokens
openssl rand -base64 32
```

Put it in `AGENT_SECRETS_KEY`, then add `OPENROUTER_API_KEY` and any optional keys.

### 4.4 Create the database tables

Alembic (in `services/rca-service`) is the only migration tool. It has two independent branches: `app` creates the app
tables in schema `public` (plain Postgres is enough), `twin` creates the plant (RCA twin) tables in schema `twin`
(needs TimescaleDB).

- **Docker stack on your laptop:** `npm run db:migrate` (`docker compose run --rm migrate`) runs `alembic upgrade heads`
  (both branches) as the owner role. The stack does this on every start.
- **Another Postgres (CloudHike, a server):** the setup wizard runs `uv run alembic upgrade app@head` for you. By hand,
  from `services/rca-service`, with [uv](https://docs.astral.sh/uv/) installed and the owner login of an empty database:

  ```bash
  MIGRATION_DATABASE_URL="postgresql+asyncpg://OWNER:PASSWORD@HOST:PORT/DB?sslmode=require" uv run alembic upgrade app@head
  ```

  (`postgresql://` works too.) This creates the app tables only. Do not run `heads` or `twin@head` there unless the
  database is TimescaleDB and you want the plant tables: migration `0001` needs that extension and fails without it.

> **Adopt an existing database (created by `drizzle-kit push`, for example on CloudHike).** The tables already exist, so
> do not run `upgrade`. First check that the live tables match `0002_app_schema` (read-only: compare `\d <table>` in
> `psql` with the SQL in `services/rca-service/alembic/versions/0002_app_schema.py`; Alembic never drops anything here
> but `CREATE TABLE` would fail on existing tables). Then tell Alembic that the app tables are already in place:
>
> ```bash
> # from services/rca-service, with MIGRATION_DATABASE_URL set as above
> uv run alembic stamp app@head
> ```
>
> This only writes the `alembic_version` table; it changes nothing else, and it marks only the `app` branch, never
> `0001`: on a database without TimescaleDB the plant tables do not exist, so they must not be recorded as applied.
> Never run destructive SQL against a live database to "fix" a difference. Ask first.

> **Upgrading an installation that used the old CloudHike Auth sign-in?** `users.password_hash` and `users.name` are now
> `NOT NULL`. Clear the users first: run `TRUNCATE users CASCADE;` in the database (this deletes all app data), then
> adopt or migrate the database as above and run `npm run create-admin`.

### 4.5 Create the first admin

```bash
npm run create-admin
```

It asks for a name and email, and prints a generated password. You can also pass `--name`, `--email` and
`--password`. If the email already has an account, it offers to make that account an admin: it also sets the new password,
re-enables the account if it was disabled, clears any lockout and signs it out everywhere.
Admins add everyone else in **Settings → Users**. People are forced to change their password on first sign-in.

### 4.6 Run

```bash
npm run dev
```

Open http://localhost:3000, sign in and create your first dashboard.

---

## 5. Environment variables

| Variable | Required | Description |
|----------|:--------:|-------------|
| `NEXT_PUBLIC_APP_URL` | ✅ | App's public URL (`http://localhost:3000` in dev). Lives in `.env` |
| `DATABASE_URL` | ✅ | Postgres URL used by the app. On a laptop it is the `blyzk_api` login of the Docker database |
| `DIRECT_URL` | — | Optional direct (non-pooled) URL. The setup wizard and `create-admin` prefer it for migrations and admin creation |
| `AGENT_SECRETS_KEY` | ✅ | 32 bytes, base64. Seals approval-card tokens |
| `OPENROUTER_API_KEY` | ✅ | Agents, web search and the cloud browser |
| `OPENROUTER_MODEL` | — | OpenRouter model slug. Defaults to `anthropic/claude-sonnet-5.5` |
| `BROWSERBASE_API_KEY` | — | Turns on the cloud browser tools |
| `COMPOSIO_API_KEY` | — | Turns on connected apps. Must be a **project key (`ak_…`)**, not a consumer key (`ck_…`) |
| `JOBS_API_URL`, `JOBS_API_KEY` | — | CloudHike Jobs for background tasks and cron schedules |
| `JOBS_TARGET_URL` | — | Public URL Jobs calls back (for example a tunnel). Without it, Jobs is off on localhost |
| `JOBS_TIMEOUT_SECONDS` | — | Optional run time limit in seconds. Defaults to 300, maximum 1800 |
| `CLOUDHIKE_CLIENT_ID`, `CLOUDHIKE_CLIENT_SECRET` | — | Optional developer app for the wizard's one-click connect |

---

## 6. Optional features

### Cloud browser (Browserbase)
Add `BROWSERBASE_API_KEY`. Agents then get browser tools, and the agent panel shows a live view. To sign the
agent in to a site, use **Sign in** on the browser card. Logins are saved per agent.

### Connected apps (Composio)
1. Create a project in the Composio developer dashboard and copy its **project API key** (`ak_…`).
2. Set `COMPOSIO_API_KEY`.
3. Open **Apps** in the sidebar and connect an app. Agents can read from it right away. Sending, posting or
   changing anything shows an approval card first.

### Scheduled widget updates and tasks (CloudHike Jobs)
Jobs has to reach your app at a public HTTPS URL.
- **Local:** run a tunnel (for example `cloudflared tunnel --url http://localhost:3000`) and set
  `JOBS_TARGET_URL` to the tunnel URL.
- **Without Jobs:** widgets and tasks still run when you open the dashboard or panel and they're due, or when
  you use **Update now** / **Run now**.

### A different model
Set `OPENROUTER_MODEL` to any OpenRouter slug, for example `openai/gpt-5.4`. Agents, web search and the cloud browser all use that model.

---

## 7. Deploying to production

1. Deploy to a host that allows long requests (agent and job routes can run 5 to 60 minutes).
   Vercel works if your plan allows long function durations.
2. Set every variable from section 5 in the host's settings. Set `NEXT_PUBLIC_APP_URL` to `https://blyzk.com`.
3. Run the Alembic migrations once against the production database (section 4.4: `uv run alembic upgrade app@head`
   from `services/rca-service` with `MIGRATION_DATABASE_URL` set), or adopt an existing database with `alembic stamp app@head`.
4. Run `npm run create-admin` once against it too (with that `DATABASE_URL` in `.env.local`) to create the first admin.
5. The setup wizard is off in production. Configure everything through env vars.

---

## 8. Troubleshooting

| Problem | Fix |
|---------|-----|
| Home page keeps showing the setup screen | `DATABASE_URL` is missing from `.env.local`. Restart `npm run dev` after editing it |
| Can't sign in | Ask an admin to reset your password in **Settings → Users**. After 5 wrong passwords an account is locked for 15 minutes. No admin yet? Run `npm run create-admin` |
| Apps page says "not set up" | `COMPOSIO_API_KEY` is missing or is a `ck_` consumer key. Use an `ak_` project key |
| No browser tools in chat | `BROWSERBASE_API_KEY` isn't set, or `OPENROUTER_API_KEY` is missing |
| Widgets don't update on their own locally | Jobs needs `JOBS_TARGET_URL` (a public tunnel). Otherwise they update when viewed |
| `npm run lint` fails | Next 16 removed `next lint`. Run `npx eslint .` instead |
| Stagehand warns about Node version | Upgrade to Node 22.18 or newer |

---

## 9. Next steps

- [README.md](README.md): overview and features
- [PROMPTS.md](PROMPTS.md): how the app was built, step by step
- [CLAUDE.md](CLAUDE.md): file map, conventions and known issues
