# XBoard.ai — AI Agentic Dashboard

XBoard.ai lets you create AI agents that search the web, use a cloud browser and work with your apps
(Gmail, Slack, Notion, LinkedIn and more). The agents turn their answers into **live dashboard widgets**
that update on a schedule.

## Features

- **AI agents**: each with a name, avatar and instructions. Chat replies stream in, with every tool step shown.
- **Tools**: web search, a webpage reader, a calculator and the current time, with safety limits.
- **Cloud browser**: agents browse in a real browser (Browserbase). You can watch live and sign in to sites for them.
- **Connected apps**: 26 apps through Composio. Agents can read freely, but anything that changes data needs your approval first.
- **Live widgets**: an agent offers designs built from real data. You pick one, then drag, resize and restyle it on your dashboard.
- **Scheduling**: widget updates and recurring tasks run on CloudHike Jobs cron schedules. Nothing starts until you confirm it.
- **Usage and plans**: token usage reports, plus Free and Pro limits on agents, widgets and tokens.
- **First-time setup**: a wizard in the browser connects CloudHike.dev and fills in `.env.local` for you.

## Tech stack

| Area | Technology |
|------|------------|
| Framework | Next.js 16 (App Router, RSC), React 19, TypeScript |
| UI | Tailwind CSS 4, shadcn/ui (base-nova, @base-ui/react), lucide-react, recharts, react-grid-layout |
| Database | PostgreSQL on CloudHike.dev + Drizzle ORM |
| Auth | CloudHike.dev Auth (email/password, Google, GitHub) |
| Agents | OpenAI Agents SDK (gpt-5.4), or Claude (claude-opus-5-5) through `@anthropic-ai/sdk` |
| Browser | Browserbase + Stagehand 3.7.3 |
| Apps | Composio (hosted MCP) |
| Background jobs | CloudHike Jobs |

## Quick start

```bash
git clone <your-repo-url> ai-agentic-dashboard
cd ai-agentic-dashboard
npm install
npm run dev
```

Open http://localhost:3000. If the app isn't configured yet, the **setup wizard** opens and walks you through
connecting CloudHike.dev, creating the database and auth, and adding your API keys.

For the full guide, including manual setup, every environment variable, deployment and troubleshooting, see
**[PROJECT_SETUP.md](PROJECT_SETUP.md)**.

## Scripts

| Command | What it does |
|---------|--------------|
| `npm run dev` | Start the dev server on port 3000 |
| `npm run build` | Production build |
| `npm run start` | Run the production build |
| `npm run db:push` | Create or update database tables from `db/schema.ts` |
| `npm run db:generate` | Generate SQL migrations |
| `npm run db:studio` | Open Drizzle Studio to browse the database |

## Project structure

```
app/            Routes: landing, auth, setup, dashboard (workspace), API routes
components/     UI: dashboard, widgets, schedules, apps, settings, setup, landing, ui (shadcn)
db/             Drizzle schema and client
lib/            Server logic: agent-runtime, widgets, schedules, apps, usage, plans, setup
hooks/          React hooks
proxy.ts        Route guard (Next 16's replacement for middleware)
```

[CLAUDE.md](CLAUDE.md) has the full file map, conventions and known issues.

## Documentation

- [PROJECT_SETUP.md](PROJECT_SETUP.md): step-by-step setup guide
- [PROMPTS.md](PROMPTS.md): the numbered prompts used to build this app, with what each step builds
- [CLAUDE.md](CLAUDE.md): architecture, file map, progress log (for developers and AI assistants)
