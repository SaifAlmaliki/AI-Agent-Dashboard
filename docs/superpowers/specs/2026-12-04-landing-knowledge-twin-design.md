# Landing page: manufacturing knowledge twin

Date: 2026-12-04 · Status: approved 2026-12-04

## Intent

The public landing page still describes a general AI dashboard (inbox, Slack, revenue, MRR). blyzk is a manufacturing knowledge twin: it connects to OPC UA and MQTT, collects logs from assets, compares and matches them, and states a root cause. Agents, the board, and approval stay in the story as how a person works with a finding.

This change rewrites the copy and replaces the hero picture. The section layout stays.

## Decisions

- Same sections, in the same order: nav, hero, picture, source strip, features, how it works, templates, safety, FAQ, close, footer.
- The page leads with the line. OPC UA, MQTT, and the knowledge twin are named under a plain headline. The hero paragraph also says agents keep the board current and wait for approval.
- One feature card, one how-it-works step, and the safety block cover agents, the board, and approval. The FAQ answers the same rule in one question. Other cards stay on logs, matching, and the cause.
- The strip names plant sources. Connected apps (Gmail, Slack, and the rest of the directory) are mentioned only in the FAQ.
- Template cards on this page are plant boards. `lib/dashboard-options.ts` and the create-dashboard wizard keep their current template names.
- The hero picture is one generated image of the product UI. It replaces `ProductPreview`.

## Non-goals

- No OPC UA client, MQTT client, log store, matching engine, or root-cause engine. Those are not in the app today. This page describes the purpose. It does not build them.
- No change to dashboard, agent, widget, schedule, or app behavior.
- No change to the logo, slogan, colors, type, or page structure.
- No second image, no factory photograph, and no coded redraw of the sales mock.

## Files

- `app/page.tsx` — all landing copy below.
- `public/landing/knowledge-twin-board.png` — the generated hero image.
- `components/landing/product-preview.tsx` — delete. It is only imported by the landing page, and it draws the sales mock (Sales Owl, revenue, Slack, HubSpot).

Leave `lib/dashboard-options.ts`, `lib/apps/catalog.ts`, and the wizard alone.

## Hero

Badge, with the existing NEW pill: **Knowledge twin**

Headline: **Find the cause on the line**

The word "cause" uses the existing blue gradient.

Paragraph:

> blyzk is the knowledge twin for your assets. It connects over OPC UA and MQTT, collects their logs, and matches them until the root cause is clear. Agents keep the board up to date, and nothing goes out until you approve it.

Buttons stay: signed-out **Sign in**, signed-in **Open your board**, plus **See how it works**.

Points under the buttons:

- OPC UA and MQTT
- Logs matched to a cause
- You approve every send

## Hero image

One landscape PNG, about 2400px wide, shown in the current picture section (`max-w-6xl`). It is a light product board in the page's blue (`#2563eb`), on a pale background, with rounded cards. It shows:

- Asset health for a line, with Press 2 stopped.
- Two logs matched in the same minute: one OPC UA tag, one MQTT message.
- A root-cause card with this sentence: "Bearing temperature on Press 2 rose 14 minutes before the stop."
- A small approval card on the board.

No revenue, inbox, deals, or sales metrics. Alt text: "Knowledge twin board: Press 2 stopped, an OPC UA tag matched to an MQTT message, root cause 14 minutes before the stop."

Use a plain `img`. The page does not use `next/image` today. The image is meaningful, so it is not `aria-hidden`.

## Source strip

Section id: `connections`. Nav label **Connections**. Footer link **Connections**. Both point at `#connections`.

Eyebrow line: **Connects to the line you already run**

The marquee stays. Its items are text chips, repeated: OPC UA, MQTT, PLCs, Historians, CMMS. No app logos, and no import of `AppLogo` on this page.

## Features

Eyebrow: **Features**

Title: **One twin. The logs behind the cause.**

Body: **Connect the assets, match what they reported, and keep the finding on the board.**

The grid spans stay: 4, 2, 2, 2, 2, 3, 3.

1. **Asset logs, collected** (span 4). OPC UA tags and MQTT messages come in from the line. Each asset keeps its own log on the twin.
   Three sample figures, same mini-stat layout:
   - Alarm · Press 2 · Stopped
   - Matched · 2 logs · same minute
   - Cause · 14 min · before the stop

   Pill color: "Stopped" is rose. "same minute" and "before the stop" are muted. Do not reuse the old rule that treats a leading "+" as good and "Churn" as a special case.

2. **Matched, not just stored** (span 2). The twin lines up a tag, a message, and the clock. What agrees stays quiet. What diverges is the trail.

3. **A named root cause** (span 2). When the logs match, blyzk states the cause in plain language: what changed, on which asset, and how long before the stop.

4. **OPC UA and MQTT** (span 2). Point blyzk at your broker and your servers. The twin keeps listening while the line runs.

5. **On every shift** (span 2). Compare this shift with the last good run. Confirm once, and it runs at the time you set.

6. **What the twin remembers** (span 3). Each finding stays on the asset. The next stop starts from the last cause, not from a blank page.

7. **Agents, the board, your OK** (span 3). Agents read the twin, pin the finding to the board, and ask before they send it anywhere.

Icons stay from `lucide-react`. Pick one existing icon per card that matches the title. No new icon package.

## How it works

Eyebrow: **How it works**

Title: **From the broker to a cause on the board**

1. **Connect the line.** Point blyzk at your OPC UA servers and MQTT broker. PLCs, historians, and the CMMS come in the same way.
2. **Match the logs.** The twin collects what each asset reported, lines up the tag, the message, and the time, and names the root cause.
3. **Pin it, then approve.** Agents put the finding on the board. Anything that gets sent waits for your OK.

## Templates

Eyebrow: **Built for the line**

Title: **Start from the board that matches the job**

Local cards on this page only. Do not read `DASHBOARD_TEMPLATES` here.

- **Line health.** Live assets, alarms, and the last match on the line you are running.
- **Maintenance.** The cause, the asset, and how long it led the stop, ready for the next job.
- **Quality.** Logs compared with the last good run, so a drift shows up before the batch does.

Dashed card: **Or start blank and let the twin suggest what to watch.**

## Safety

Eyebrow: **Safety**

Title: **The twin can read the line. It asks before it acts.**

- **Approval before anything is sent.** Reading logs is automatic. A note, a post, or a change waits for your click.
- **Plant data stays on the twin.** Logs from OPC UA and MQTT are not sent out to the open web.
- **A schedule repeats only what you confirmed.** The comparison, the time, and the destination are fixed when you confirm.
- **Connections stay sealed.** Broker and server credentials stay on the server, and each approval works once.

These four sentences are claims about the intended product. Shipping this page does not implement them.

## FAQ

- **What is blyzk?** The knowledge twin for your assets. It connects over OPC UA and MQTT, collects their logs, matches them, and states the root cause. Agents keep that finding on a board.
- **Do I need my own AI key?** No. Agents run on the built-in model.
- **Can an agent send a finding without me?** No. Anything that leaves the board shows an approval card first. A schedule can only repeat the action you confirmed.
- **How often does the twin look?** On the schedule you set, by shift or by the clock. You can also run a match now.
- **Which systems does it connect to?** OPC UA, MQTT, PLCs, historians, and a CMMS. Agents can also use the connected apps, including Gmail, Slack, and the rest of the directory, when you want a finding sent on.

The last answer may include the live count from `APPS.length` ("the N connected apps"). It must not be a list of SaaS products in the hero or the strip.

## Close and footer

Close title: **Find the cause on your line.**

Close body: **Connect OPC UA and MQTT, and put the first finding on the board.**

The button still uses the signed-in / signed-out label.

Footer: **A knowledge twin that matches asset logs and asks before it acts.**

## Verification

With the app configured, open `/` signed out:

- Hero, strip, features, steps, three plant cards, safety, FAQ, and close use the copy above.
- The hero image shows Press 2, a matched OPC UA tag and MQTT message, a root cause, and an approval card.
- The strip has the five plant sources and no SaaS logos.
- Nav and footer say Connections and land on the strip.
- Sign in and Open your board still go to `/sign-in` and `/dashboard`.
- Create-dashboard still shows the existing template names.

Also check the hero at a narrow width: headline wraps, the image does not overflow, and the feature grid stacks.

An unconfigured install still shows the setup screen, not this page.
