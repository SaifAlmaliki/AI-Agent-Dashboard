# Project Setup Guide — XBoard.ai

This guide gets XBoard.ai running on your machine. You can use the **setup wizard** (easiest) or set it up
**manually**.

---

## 1. Requirements

| Tool | Version | Notes |
|------|---------|-------|
| Node.js | **20.19 or newer** (22 LTS recommended) | Stagehand 3.7.3 asks for ≥ 20.19 |
| npm | 10+ | Comes with Node |
| Git | any | |

Accounts you'll need:

| Service | Needed for | Required? |
|---------|-----------|-----------|
| [CloudHike.dev](https://cloudhike.dev) | Postgres database, sign-in, background jobs | **Yes** |
| [OpenAI](https://platform.openai.com) | Agents (default), web search, cloud browser | **Yes** |
| [Anthropic](https://platform.claude.com) | Agents on Claude (`AI_PROVIDER=anthropic`) | Optional |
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
2. **Project and services.** Pick or create a project. The wizard deploys Postgres, Auth and (optionally)
   Jobs, waits until they're ready, writes their values into `.env.local` and creates the database tables.
3. **API keys.** Enter your OpenAI key (required) and, if you have them, Anthropic, Browserbase and Composio keys.
4. **Create your account.** Sign up, then create your first dashboard.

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

1. In the CloudHike dashboard, create a project and deploy **Postgres** and **Auth** (plus **Jobs** if you
   want scheduled updates and background tasks).
2. Copy the project's environment values into `.env.local`: `DATABASE_URL`, `DIRECT_URL`, `AUTH_URL`,
   `AUTH_PUBLISHABLE_KEY`, `AUTH_SECRET_KEY` and, for Jobs, `JOBS_API_URL` and `JOBS_API_KEY`.
3. In **Auth → Sites users can return to**, add `http://localhost:3000` (and your production URL later).
4. For Google and GitHub sign-in, choose shared or your own OAuth credentials in the Auth settings.

### 4.3 Add the AI keys and app secret

```bash
# Generate the key that seals approval tokens
openssl rand -base64 32
```

Put it in `AGENT_SECRETS_KEY`, then add `OPENAI_API_KEY` and any optional keys.

### 4.4 Create the database tables

```bash
npm run db:push
```

This creates the tables in `db/schema.ts` in the `public` schema. CloudHike Auth owns the `auth` schema, which
drizzle-kit leaves alone.

### 4.5 Run

```bash
npm run dev
```

Open http://localhost:3000, sign up and create your first dashboard.

---

## 5. Environment variables

| Variable | Required | Description |
|----------|:--------:|-------------|
| `NEXT_PUBLIC_APP_URL` | ✅ | App's public URL (`http://localhost:3000` in dev). Lives in `.env` |
| `DATABASE_URL` | ✅ | Pooled Postgres URL used by the app |
| `DIRECT_URL` | ✅ | Direct Postgres URL used by drizzle-kit |
| `AUTH_URL` | ✅ | CloudHike Auth endpoint |
| `AUTH_PUBLISHABLE_KEY` | ✅ | CloudHike Auth publishable key |
| `AUTH_SECRET_KEY` | ✅ | CloudHike Auth secret (server only) |
| `AGENT_SECRETS_KEY` | ✅ | 32 bytes, base64. Seals approval-card tokens |
| `AI_PROVIDER` | — | `openai` (default, gpt-5.4) or `anthropic` (claude-opus-5-5) |
| `OPENAI_API_KEY` | ✅ | Agents, web search and the cloud browser (always needed for the browser) |
| `ANTHROPIC_API_KEY` | — | Needed when `AI_PROVIDER=anthropic` |
| `BROWSERBASE_API_KEY` | — | Turns on the cloud browser tools |
| `COMPOSIO_API_KEY` | — | Turns on connected apps. Must be a **project key (`ak_…`)**, not a consumer key (`ck_…`) |
| `JOBS_API_URL`, `JOBS_API_KEY` | — | CloudHike Jobs for background tasks and cron schedules |
| `JOBS_TARGET_URL` | — | Public URL Jobs calls back (for example a tunnel). Without it, Jobs is off on localhost |
| `JOBS_TIMEOUT_SECONDS` | — | Run time limit: 300 on Free, up to 1800 on Pro (Vercel Pro function limit) |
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

### Claude instead of OpenAI
Set `AI_PROVIDER=anthropic` and `ANTHROPIC_API_KEY`. Keep `OPENAI_API_KEY`, because the cloud browser still runs on OpenAI.

---

## 7. Deploying to production

1. Deploy to a host that allows long requests (agent and job routes can run 5 to 60 minutes).
   Vercel works if your plan allows long function durations.
2. Set every variable from section 5 in the host's settings. Set `NEXT_PUBLIC_APP_URL` to your domain.
3. Add the production URL to CloudHike **Auth → Sites users can return to**.
4. Run `npm run db:push` once against the production database (from your machine, with that `DIRECT_URL`).
5. The setup wizard is off in production. Configure everything through env vars.

---

## 8. Plans

New users start on **Free** (2 agents, 5 widgets, 500K tokens a month). **Pro** allows 20 agents, 100 widgets
and 10M tokens. Payments aren't connected yet, so to upgrade a user, set `users.plan` to `pro` in the database
(for example with `npm run db:studio`).

---

## 9. Troubleshooting

| Problem | Fix |
|---------|-----|
| Home page keeps showing the setup screen | `DATABASE_URL` or `AUTH_*` is missing from `.env.local`. Restart `npm run dev` after editing it |
| Sign-in with Google/GitHub returns an error | Add your URL to CloudHike **Auth → Sites users can return to** |
| Apps page says "not set up" | `COMPOSIO_API_KEY` is missing or is a `ck_` consumer key. Use an `ak_` project key |
| No browser tools in chat | `BROWSERBASE_API_KEY` isn't set, or `OPENAI_API_KEY` is missing |
| Widgets don't update on their own locally | Jobs needs `JOBS_TARGET_URL` (a public tunnel). Otherwise they update when viewed |
| "Token limit reached" | The monthly plan limit was hit. Raise the user's plan or wait until the 1st (UTC) |
| `npm run lint` fails | Next 16 removed `next lint`. Run `npx eslint .` instead |
| Stagehand warns about Node version | Upgrade to Node 20.19+ (22 LTS recommended) |

---

## 10. Next steps

- [README.md](README.md): overview and features
- [PROMPTS.md](PROMPTS.md): how the app was built, step by step
- [CLAUDE.md](CLAUDE.md): file map, conventions and known issues
