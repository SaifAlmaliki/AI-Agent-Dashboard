# blyzk — Build Prompts

This file lists the prompts used to build blyzk (the AI Agentic Dashboard; formerly XBoard.ai), in the order they were
given. Each step has:

- **What we're building**: the feature and why it exists
- **Prompt**: what to give the AI coding assistant (Claude Code)
- **Result**: what the step adds, and the main files it touches

The prompts are rewritten from the project's Progress Log in [CLAUDE.md](CLAUDE.md), so they're cleaned-up
versions, not word-for-word copies. You can replay them in order on an empty folder to rebuild the app,
or use one on its own to build that feature into another project.

> **Tip:** Start every session by letting the assistant read `CLAUDE.md`. It holds the stack, file map and
> conventions, so the assistant doesn't have to scan the whole repo. Ask it to update `CLAUDE.md` after each step.

---

## Contents

| # | Phase | Step |
|---|-------|------|
| 1 | Foundation | Scaffold the project |
| 2 | Foundation | Database and authentication on CloudHike.dev |
| 3 | Foundation | Brand theme, landing page and app shell |
| 4 | Foundation | Onboarding: create your first dashboard |
| 5 | Foundation | Dashboard workspace shell (sidebar, switcher, header) |
| 6 | Agents | Create AI Agent dialog |
| 7 | Agents | Agent avatars as character portraits |
| 8 | Agents | Agent chat page (UI with sample data) |
| 9 | Agents | Inline editing in the agent panel |
| 10 | Agent runtime | OpenAI Agents SDK runtime with streaming chat |
| 11 | Agent runtime | Default tools: web search, webpage reader, calculator, time |
| 12 | Agent runtime | Cloud browser (Browserbase + Stagehand) and background jobs |
| 13 | Integrations | Connected apps through Composio, with approval cards |
| 14 | Integrations | Don't redo work after Connect / Approve / Sign in |
| 15 | Integrations | Saved browser logins |
| 16 | Integrations | Saved chat history |
| 17 | Widgets | AI-built dashboard widgets with scheduled updates |
| 18 | Widgets | Safer widget updates (merge, one extra save turn) |
| 19 | Widgets | Widget styles, illustrations and "Edit with AI" |
| 20 | Scheduling | Scheduled tasks with a confirm form |
| 21 | Scheduling | Scheduled tasks that send or post (with permissions) |
| 22 | Widgets | Widget forms (13 visual layouts) |
| 23 | Settings | Usage settings and token tracking |
| 24 | Platform | One built-in model; remove bring-your-own AI |
| 25 | Integrations | Social media apps |
| 26 | Dashboard | Drag, resize and customize the dashboard |
| 27 | Widgets | Gallery-style rich widgets |
| 28 | Widgets | Redesign the widget Customize drawer |
| 29 | Brand | Rename to XBoard.ai and new landing page |
| 30 | Agents | New chat button |
| 31 | Billing | Removed: Free and Pro plans (B2B, no subscriptions) |
| 32 | Platform | Claude as the platform model |
| 33 | Setup | First-time setup wizard |
| 34 | Docs | This file, README and setup guide |

---

# Phase 1 — Foundation

## 1. Scaffold the project

**What we're building:** The empty base: Next.js App Router with TypeScript, Tailwind 4, shadcn/ui and Drizzle,
plus a `CLAUDE.md` that later prompts rely on.

**Prompt:**
```text
Create a new Next.js 16 app (App Router, TypeScript strict, Tailwind CSS 4) called ai-agentic-dashboard.
Add shadcn/ui (style base-nova, built on @base-ui/react) with lucide-react icons, and install the full set of
shadcn components. Add Drizzle ORM with the postgres driver and drizzle-kit, with db:generate, db:push
and db:studio scripts. Use the @/* path alias.

Next 16 has breaking changes, so read node_modules/next/dist/docs before using unfamiliar APIs.

Then create CLAUDE.md as the source of truth: stack, scripts, env vars, a file map, conventions,
known issues and a progress log. Keep it short so future sessions read it instead of scanning the repo.
```

**Result:** Project skeleton, `components/ui/*`, `db/`, `drizzle.config.ts`, `CLAUDE.md`.

---

## 2. Database and authentication on CloudHike.dev

**What we're building:** Real sign-in and sign-up. CloudHike.dev hosts both the Postgres database and the
auth service (email/password, Google, GitHub), so we don't run our own auth server.

**Prompt:**
```text
Use the CloudHike MCP server to create a project "ai-agentic-dashboard" with Postgres and Auth, then write
its environment into .env.local (DATABASE_URL, DIRECT_URL, AUTH_URL, AUTH_PUBLISHABLE_KEY, AUTH_SECRET_KEY).
Never print the secret values.

Build:
- lib/cloudhike-auth.ts: calls to the CloudHike Auth HTTP API (sign up, sign in, get session, sign out,
  social sign-in URL for Google and GitHub).
- lib/session.ts: an HTTP-only session_token cookie, getSession() and requireUser().
- Sign-in and sign-up pages with Google, GitHub and email/password, using Server Actions.
- /auth/callback that reads the token from the URL fragment after Google/GitHub sign-in.
- A public.users table synced on every sign-in.
- proxy.ts (Next 16's replacement for middleware) that sends /dashboard/* to /sign-in without a session cookie.

Better-auth was installed earlier; it's replaced by this and can be removed later.
```

**Result:** `app/(auth)/*`, `app/auth/callback`, `lib/cloudhike-auth.ts`, `lib/session.ts`, `lib/users.ts`, `proxy.ts`, `users` table.

---

## 3. Brand theme, landing page and app shell

**What we're building:** A consistent look: blue theme, fonts, a landing page and a split-screen auth layout.

**Prompt:**
```text
Refresh the UI:
- Blue theme tokens in app/globals.css for light and dark (primary #2563eb), radius .875rem.
- Fonts: Plus Jakarta Sans for text and headings, Geist Mono for code.
- A landing page with a hero and a call to action (goes to /dashboard when signed in).
- Auth pages as a split screen: form on the left, a blue showcase panel on the right on large screens.
- A logo component in components/brand.
```

**Result:** `app/globals.css`, `app/layout.tsx`, `app/page.tsx`, `app/(auth)/layout.tsx`, `components/brand/logo.tsx`.

---

## 4. Onboarding: create your first dashboard

**What we're building:** New users name their dashboard and pick a starting template before they see the app.

**Prompt:**
```text
Add a dashboards table (id, userId, name, icon, color, template, timestamps).
Build /dashboard/create as a 2-step wizard: (1) name, icon and color, (2) template (blank, creator, daily,
business, developer, marketing) with a small preview of each. Saving inserts the dashboard, makes it active
and redirects to /dashboard. Until a user has a dashboard, /dashboard redirects to the wizard.
```

**Result:** `dashboards` table, `app/dashboard/create/*`, `components/dashboard/create-dashboard-wizard.tsx`, `lib/dashboard-options.ts`.

---

## 5. Dashboard workspace shell

**What we're building:** The frame every signed-in page lives in: collapsible sidebar, dashboard switcher, header.

**Prompt:**
```text
Create a (workspace) route group under /dashboard with a layout that:
- requires a user, and redirects to /dashboard/create if they have no dashboard
- shows a collapsible sidebar (icon mode, state saved in a cookie) with the logo, a dashboard switcher
  (multiple dashboards; the active one is stored in an active_dashboard cookie and ownership is checked),
  a Dashboard link, an agents section with an empty state, and the user menu
- shows a header with the sidebar trigger, page title, a notifications bell and the avatar menu.
/dashboard shows a "No widgets added yet" empty state. Allow creating more dashboards from the switcher.
```

**Result:** `app/dashboard/(workspace)/layout.tsx`, `components/dashboard/app-sidebar.tsx`, `dashboard-header.tsx`, `lib/dashboards.ts`.

---

# Phase 2 — Agents

## 6. Create AI Agent dialog

**What we're building:** Users create named AI agents, each with an avatar, color and custom instructions.

**Prompt:**
```text
Add an agents table (id, userId, name, avatar, color, instructions, timestamps).
Add a "Create AI Agent" button in the sidebar that opens a dialog: name, avatar picker, color, instructions.
Save with a Server Action that validates the input. The sidebar's agent list updates right after creating.
```

**Result:** `agents` table, `components/dashboard/create-agent-dialog.tsx`, `createAgentAction` in `app/dashboard/actions.ts`, `lib/agents.ts`.

---

## 7. Agent avatars as character portraits

**What we're building:** Friendlier agent identities.

**Prompt:**
```text
Redraw the agent avatars as full-bleed inline SVG character portraits: robot, astronaut, sun, cat, bear,
bunny, owl, ghost, cloud, alien. Tint them with currentColor so the agent's color shows, with a few fixed
accent colors. Keep the stored avatar keys the same so existing agents still work.
```

**Result:** `components/dashboard/agent-avatar.tsx`.

---

## 8. Agent chat page (UI with sample data)

**What we're building:** The page where you talk to an agent, built first with sample data so the layout can be reviewed.

**Prompt:**
```text
Create /dashboard/agents/[agentId] (404 if the agent isn't the user's). Left: a chat with messages and a
composer (attach, send). Right: a config panel with the agent's instructions, a cloud browser preview with
a "view larger" option, and a schedule history. On small screens the panel opens as a sheet.
Link sidebar agents to this page. Use sample data for now.
```

**Result:** `app/dashboard/(workspace)/agents/[agentId]/page.tsx`, `agent-chat.tsx`, `agent-config-panel.tsx`, `agent-details-sheet.tsx`.

---

## 9. Inline editing in the agent panel

**What we're building:** Change an agent without a separate settings page.

**Prompt:**
```text
In the agent config panel, make the avatar, name and instructions editable inline, saved through an
owner-checked updateAgentAction. Separate the panel's sections with dividers.
```

**Result:** `agent-config-editors.tsx`, `agent-panel-section.tsx`, `updateAgentAction`.

---

# Phase 3 — Agent runtime

## 10. OpenAI Agents SDK runtime with streaming chat

**What we're building:** Agents actually answer. The server runs the agent and streams its reply and tool steps to the chat.

**Prompt:**
```text
Add the agent runtime in lib/agent-runtime using the OpenAI Agents SDK (@openai/agents, openai, zod):
- streamAgentReply(agent, messages, signal) that streams text and tool events
- instructions built from core rules + the agent's name and today's date + its tools + the owner's instructions
- a tool registry (tools/index.ts) so integrations can be added later
- POST /api/agents/[agentId]/chat that checks the owner and streams NDJSON events
- user-safe error messages that never forward the provider's error text
- a shared protocol.ts with message and event types used by both server and browser.
Connect the chat UI to the route.
```

**Result:** `lib/agent-runtime/run.ts`, `instructions.ts`, `errors.ts`, `protocol.ts`, `tools/index.ts`, `app/api/agents/[agentId]/chat/route.ts`.

---

## 11. Default tools

**What we're building:** Every agent can search the web, read pages, do math and tell the time, safely.

**Prompt:**
```text
Give every agent these tools:
- web_search (OpenAI hosted search, wrapped as a function tool)
- read_webpage: public pages only, GET, standard ports, size and time limits, redirects re-checked, and the
  address checked at connection time (undici) so DNS rebinding can't reach private networks
- calculator with its own parser (no eval)
- current_time with IANA time zones.
Add per-run limits on searches and pages. Show tool steps in the chat and make URLs clickable.
```

**Result:** `tools/web-search.ts`, `read-webpage.ts`, `calculator.ts`, `current-time.ts`, `budget.ts`, `endpoint.ts`.

---

## 12. Cloud browser and background jobs

**What we're building:** Agents can use a real browser in the cloud (and the user can watch it), and long tasks run in the background.

**Prompt:**
```text
Add a cloud browser with Browserbase and Stagehand 3.7.3:
- browser tools: open, act, read page, scroll, extract, find actions, request login
- one session per run that opens on first use and always closes; a DB lease (agent_browsers) so one
  agent context runs one session at a time
- a per-agent login context; the user signs in through an interactive live view dialog
- a private-data guard: after the agent has been on a signed-in site, search and page-reading tools turn
  off, so private data can't be sent elsewhere
- a live preview card in the agent panel.
Set maxTurns to 40 for chat and 150 for background runs, with a final no-tools wrap-up answer when turns run out.

Deploy CloudHike Jobs for long tasks: start_background_task queues a task, Jobs calls a signed
/api/jobs/agent-tasks route that runs it and saves the result, and the panel lists tasks.
```

**Result:** `lib/agent-runtime/browser/*`, `tools/browser.ts`, `limits.ts`, `wrap-up.ts`, `lib/jobs.ts`, `lib/agent-tasks.ts`, `agent_browsers` and `agent_tasks` tables, browser and tasks routes.

---

# Phase 4 — Integrations

## 13. Connected apps through Composio

**What we're building:** Agents work with the user's Gmail, Slack, Notion and more, but can only change things after the user approves.

**Prompt:**
```text
Integrate Composio (@composio/core) for connected apps:
- lib/apps/catalog.ts: a client-safe catalog of 20 apps with categories
- an Apps page: search, filter, status, a details dialog with connect/disconnect (popup + polling)
- agents reach the apps through Composio's hosted MCP, one session per run
- tools: check_app_connection (shows a Connect card), app_find_actions, app_run_action
- read-only actions run directly; anything that changes data becomes an approval card. The approved action
  runs from an encrypted, single-use token bound to the user and agent (AES-256-GCM, AGENT_SECRETS_KEY),
  without asking the model again
- reading an app trips the private-data guard
- result cards in chat (list, fields, table, text) built from data, never markup.
```

**Result:** `lib/apps/*`, `lib/agent-runtime/apps/*`, `tools/apps.ts`, `tools/show-result.ts`, `components/apps/*`, `components/dashboard/chat-cards.tsx`, apps and approve routes.

---

## 14. Don't redo work after Connect / Approve / Sign in

**What we're building:** When the user connects an app or approves an action, the agent continues instead of starting over.

**Prompt:**
```text
When a run pauses for a Connect card, an approval or a browser sign-in, the next reply redoes all the work.
Add a work_log event that carries public tool results (never private data) back with the history, so the
next run continues. Agents should check the app connection before anything else, then finish the request
in one reply.
```

**Result:** `lib/agent-runtime/work-log.ts`, updated instructions.

---

## 15. Saved browser logins

**What we're building:** The browser stays signed in to sites between runs.

**Prompt:**
```text
Test that a Browserbase context keeps logins through close, a dropped connection and a timeout.
Give agents the list of sites they're signed in to, and refuse browser_request_login for a saved site until
the run has actually opened it and found it signed out. Don't add a proxy (country-level proxies changed
city, ISP and timezone every session).
```

**Result:** `signedInHosts` in `agent_browsers`, updated browser tools.

---

## 16. Saved chat history

**What we're building:** Conversations survive reloads, and the server (not the browser) decides what the model sees.

**Prompt:**
```text
Add agent_messages (with a seq column for order and paging) and agent_approvals.
The chat route saves the user's message, builds the model's history from the database (latest 50 messages
or 200k characters), and saves the reply. The chat loads the latest 10 messages and 10 more when you scroll
up. Each approval is single-use and its result shows after reload. Background task results join the chat.
In the panel, remove the Tools section and always show the browser card ("Computer sleeping…" when idle).
```

**Result:** `lib/agent-messages.ts`, `api/agents/[agentId]/messages/route.ts`, tables `agent_messages` and `agent_approvals`.

---

# Phase 5 — Widgets and scheduling

## 17. AI-built dashboard widgets with scheduled updates

**What we're building:** The core idea: an agent turns an answer into a live widget on the dashboard that keeps itself updated.

**Prompt:**
```text
Add widgets. In chat, an agent can offer to turn its answer into a widget. If the user says yes, it shows 2
designs with the real data; picking one adds it at Medium size to the active dashboard and to a strip above
the chat. Widgets have Small/Medium/Large, delete and "Update now".
Widgets hold data only (no markup or remote images). Each widget gets a CloudHike Jobs cron schedule that runs
a read-only agent update which only replaces its data, and overdue widgets catch up when viewed.
Replace the panel's sample schedule history with the real scheduled updates.
```

**Result:** `widgets` table, `lib/widgets/*`, `tools/widgets.ts`, `components/widgets/*`, widget and widget-refresh routes.

---

## 18. Safer widget updates

**What we're building:** Updates that don't lose or invent data.

**Prompt:**
```text
Two fixes for widget updates:
1. If an update run fetched data but ended without saving, give it one more turn with only the save tool.
2. Merge updates: a field the source didn't return keeps its old value. Don't push the model to fill every
   field (it padded a chart with made-up points). Draw a one-point chart from two points.
```

**Result:** `saveWidgetDataFromRun` in `wrap-up.ts`, `mergeWidgetData` in `widgets/spec.ts`.

---

## 19. Widget styles, illustrations and "Edit with AI"

**What we're building:** Widgets that look distinct, and a safe way to change them by asking.

**Prompt:**
```text
Add 6 widget styles (classic, illustrated, pop, glass, neon, editorial), 7 new color themes with checked
contrast, and 20 colorful SVG illustrations. Agents offer up to 4 designs, each a different style.
Add "Edit with AI" on a widget: asking for a change (here or in chat) produces a review card from
propose_widget_edit, and only clicking Apply changes the widget, including its title, data and schedule.
```

**Result:** `lib/widgets/themes.tsx`, `components/widgets/widget-art.tsx`, `widget-edit-dialog.tsx`, `lib/widgets/edit.ts`.

---

## 20. Scheduled tasks with a confirm form

**What we're building:** "Do this every morning" — recurring agent tasks the user confirms before anything runs.

**Prompt:**
```text
Add agent_schedules and a propose_schedule tool. The agent shows a form card in chat with date, time,
frequency (once, interval, daily, weekly, monthly) and timezone; only the user's Confirm creates the Jobs
cron schedule. Move widgets to the same schedule rule (migrate existing data, keep their times) with a
default of twice a day around 8 AM and 6 PM, a schedule card after adding one, and "Update schedule" in the
widget menu. The panel's Scheduling section gets Widget Scheduling, Regular Scheduling and History tabs with
pause toggles. Runs record browser use, wait for a busy browser, skip duplicate deliveries, and can refresh
a linked widget.
```

**Result:** `lib/schedules/*`, `tools/schedules.ts`, `components/schedules/*`, schedule routes.

---

## 21. Scheduled tasks that send or post

**What we're building:** A scheduled task can send an email or post a message, but only exactly what the user confirmed.

**Prompt:**
```text
Let scheduled tasks send or post when the user asks. The agent lists the exact action on the schedule
form, and the user confirms it. Enforce on the server, in app_run_action: only the confirmed action, the
destination from the form is forced, extra recipients are refused, no repeats, and a cap per run.
The History tab shows exactly what each run sent.
```

**Result:** `lib/schedules/permissions.ts`, updated `tools/apps.ts`.

---

## 22. Widget forms

**What we're building:** Real visual variety: the layout changes, not only the colors.

**Prompt:**
```text
Replace block layouts with 13 visual forms: number, trend, bars, heat, gauge, waffle, ranking, split,
tiles, feed, podium, timeline, scene. Draw each at all three sizes (remove the separate model call that
built sizes). The data decides which forms are possible (a chart needs 3+ real points), and new designs
can't repeat a form and style already on the user's dashboard. Remove the card footer, note and subtitle.
Existing widgets draw in the closest form with no data change.
```

**Result:** `components/widgets/widget-forms.tsx`, `formFits` and `resolveWidgetForm` in `widgets/spec.ts`.

---

# Phase 6 — Platform, settings and polish

## 23. Usage settings and token tracking

**What we're building:** Users see how many tokens their agents use.

**Prompt:**
```text
Add an ai_usage table and record the tokens of every run (agent, browser model, web search).
Add Settings → Usage with a range picker (7/30/90 days): totals, a daily token chart, and breakdowns by
model, agent, activity and kind.
```

**Result:** `lib/usage/*`, `app/dashboard/(workspace)/settings/usage`, `components/settings/usage-view.tsx`, `usage-chart.tsx`.

---

## 24. One built-in model; remove bring-your-own AI

**What we're building:** A simpler product: every agent runs on the platform's model.

**Prompt:**
```text
Fix the built-in model to gpt-5.4 for agents, web search and the browser.
Remove bring-your-own AI entirely (API keys, the AI Models settings page, per-agent model columns): plan
logins like Claude Pro or ChatGPT can't be used by third-party apps. Settings keeps only Usage, with a
single-series daily chart. Don't push the dropped columns yet; list it as pending in CLAUDE.md.
```

**Result:** `lib/agent-runtime/model.ts`; AI Models settings removed.

---

## 25. Social media apps

**What we're building:** Agents can read and post on social platforms.

**Prompt:**
```text
Add LinkedIn, Reddit, Instagram, Facebook, YouTube and Pinterest in a new "Social media" category.
Teach the read-only policy that "post" right after a read verb is a noun, plus LOAD and *_DETAILS.
Scheduled posts can't change subreddit, page, board, account, reply target or audience unless the form
set it.
```

**Result:** `lib/apps/catalog.ts`, `lib/agent-runtime/apps/action-policy.ts`, `schedules/permissions.ts`.

---

## 26. Drag, resize and customize the dashboard

**What we're building:** A dashboard you arrange yourself, and widgets you can restyle.

**Prompt:**
```text
Use react-grid-layout 2.x: widgets drag anywhere on a 12-column snapping grid and resize from any corner,
others move aside, optional auto-arrange; save on drop. Stack widgets under 860px.
Add a Customize drawer per widget: layout, background (solid, gradient, https image), radius, shadow,
border, padding, text color/size/font, title style, header toggles and update schedule, with a live preview;
plus Duplicate, Lock and Reset design. Add a dashboard background and pattern drawer.
New columns: widgets.layout, widgets.appearance, widgets.locked, dashboards.appearance.
```

**Result:** `lib/widgets/layout.ts`, `appearance.ts`, `components/widgets/widget-grid.tsx`, `components/widgets/customize/*`, layout and appearance routes.

---

## 27. Gallery-style rich widgets

**What we're building:** Widgets that look like polished app widgets (see the memory note on widget design direction).

**Prompt:**
```text
Add 13 composed widget forms modeled on real app widgets: KPI strip over a chart, rows with logos,
sparklines and change pills, checklist, inbox chips, news tiles, agent activity, agenda, forecast strip,
rings, dials, meters, donut, briefing cards. Give trend, bars, heat, number and scene change pills and
stat chips. Add a "clean" style. Data gains item value/delta/status/done/trend/logo, a figure icon and
goals (all optional, old rows still read). Designs in one proposal must come from different layout
families when the data allows.
```

**Result:** `components/widgets/widget-forms-rich.tsx`, `widget-parts.tsx`, `FORM_FAMILY` in `widgets/spec.ts`.

---

## 28. Redesign the widget Customize drawer

**What we're building:** Fixes to the drawer from step 26.

**Prompt:**
```text
Fix the widget Customize drawer: the tab bar overflows (override Tabs' fixed h-8), the preview should
measure the drawer instead of a fixed 392px, the toolbar should show the size name, the lock state should
be a banner on Layout with disabled controls, and sections in each tab should be split by rules.
SliderField takes `disabled`.
```

**Result:** `components/widgets/customize/widget-customize-drawer.tsx`, `controls.tsx`.

---

## 29. Rename to XBoard.ai and new landing page

**What we're building:** The product's name and a landing page that explains it.

**Prompt:**
```text
Rename the app to XBoard.ai everywhere (logo, sidebar, metadata, agent instructions, built-in model label,
fetch user agent). New logo mark: a blue tile with a 2×2 board forming an X.
Build a professional landing page: sticky nav, hero with a static product mock, a marquee of connected
apps, a features bento grid, how it works, templates, safety, FAQ, CTA and footer.
```

**Result:** `components/brand/logo.tsx`, `app/page.tsx`, `components/landing/product-preview.tsx`.

---

## 30. New chat button

**What we're building:** Start fresh with an agent.

**Prompt:**
```text
Add a bar at the top of the agent chat with a "New chat" button. After a confirm, it deletes all saved
messages with that agent so the next reply starts with no history. Approval records, widgets, schedules
and tasks stay.
```

**Result:** `DELETE` on `api/agents/[agentId]/messages`, `clearConversation`.

---

## 31. Free and Pro plans with limits

**What we're building:** Pricing tiers that cap agents, widgets and tokens.

**Prompt:**
```text
Add plans: Free (2 agents, 5 widgets, 500K tokens a month) and Pro ($19: 20 agents, 100 widgets,
10M tokens). Add users.plan (default free). Enforce limits when creating an agent, picking, duplicating or
proposing a widget, and at the start of every agent run (tokens = input + output since the 1st, UTC).
Add Settings → Plan & pricing with usage meters and a pricing table linking to tubeguruji.com/#pricing,
and an "Upgrade to Pro" item in the sidebar for Free users.
```

**Result:** `lib/plans.ts`, `lib/plan-limits.ts`, `settings/plan`, `components/settings/plan-view.tsx`.

**Removed 2026-12-04.** blyzk is B2B, so this step was reversed: no plans, no plan page, no TubeGuruji, and no agent, widget or token caps. Usage reporting stays. `/dashboard/settings/plan` redirects to usage.

---

## 32. Claude as the platform model

**What we're building:** The platform can run its agents on Claude instead of OpenAI with one env var.

**Prompt:**
```text
Add AI_PROVIDER (openai default | anthropic). With anthropic, agents run on claude-opus-5-5 through
@anthropic-ai/sdk, using a custom Agents SDK Model (anthropic-model.ts): streamed Messages API, function
tools, thinking blocks replayed within a run, medium effort, prompt caching. Web search follows the provider
(Claude's web search tool). The browser stays on OpenAI. Rename BUILTIN_MODEL_NAME to OPENAI_MODEL_NAME.
```

**Result:** `lib/agent-runtime/model.ts`, `anthropic-model.ts`, `tools/web-search.ts`.

---

## 33. First-time setup wizard

**What we're building:** Anyone who clones the repo can get it running from the browser without editing env files.

**Prompt:**
```text
When the app isn't configured (no DATABASE_URL or AUTH_*), show a setup wizard on / (and /setup in dev),
dev + localhost only:
1. Connect CloudHike.dev (OAuth developer app, or a workspace API key)
2. Pick or create a project, deploy Postgres + Auth (+ Jobs), wait for them, merge the project's env into
   .env.local, and create the tables with drizzle-kit push
3. Enter OpenAI / Anthropic / Browserbase / Composio keys
4. Create your account.
Never show secret values, only whether each one is set. Create the db client lazily so the new
DATABASE_URL works without a restart.
```

**Result:** `app/setup/*`, `app/api/setup/cloudhike/*`, `lib/setup/*`, `components/setup/*`.

---

## 34. This file, README and setup guide

**What we're building:** Documentation for people who clone or learn from the project.

**Prompt:**
```text
Create PROMPTS.md with all the prompts we used to build this application, numbered, each with an explanation
of what we're building in that step. Also add README.md and PROJECT_SETUP.md with a proper setup guide.
```

**Result:** `PROMPTS.md`, `README.md`, `PROJECT_SETUP.md`.

---

## Prompting tips that worked on this project

1. **Keep `CLAUDE.md` current.** Ask for a Progress Log line and file map update after each step. It saves
   every later session from re-reading the repo.
2. **Build the UI with sample data first** (step 8), then wire it to real data (steps 10–16).
3. **Say what must never happen**, not only what should: "only Confirm creates the schedule", "never forward
   provider error text", "data only, no markup". These rules shaped the safety model.
4. **Ask for changes as review cards** (approvals, widget edits, schedules) so the user, not the model,
   makes the final call.
5. **Name what to keep** when changing data shapes: "existing widgets keep their times", "old rows read fine".
