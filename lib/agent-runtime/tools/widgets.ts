import { tool } from "@openai/agents";
import { z } from "zod";
import type { BrowserGuard } from "@/lib/agent-runtime/browser/run";
import type { AgentRunEvent } from "@/lib/agent-runtime/protocol";
import { findApp } from "@/lib/apps/catalog";
import { modelScheduleSchema, ruleFromModel } from "@/lib/schedules/model-input";
import { defaultWidgetRule, describeRule, ruleProblem, type ScheduleRule } from "@/lib/schedules/rule";
import { userMessage, type ApiAuth, type ApiFailure } from "@/lib/api/client";
import { getWidget, listWidgets, proposeWidget, writeWidgetData } from "@/lib/api/widgets";
import {
  cleanWidgetData,
  dataHasContent,
  fittingForms,
  FORM_FAMILY,
  formFits,
  MAX_PROPOSED_DESIGNS,
  mergeWidgetData,
  resolveWidgetForm,
  styleNeedsArt,
  WIDGET_FORMS,
  WIDGET_ICONS,
  WIDGET_ILLUSTRATIONS,
  WIDGET_PATTERNS,
  WIDGET_STYLES,
  WIDGET_THEMES,
  type WidgetData,
  type WidgetDesign,
  type WidgetEditField,
  type WidgetForm,
  type WidgetStyle,
} from "@/lib/widgets/spec";

type Owner = { userId: string; agentId: string; auth: ApiAuth };

const figureSchema = z.object({
  label: z.string().describe("One or two words, such as: Open issues."),
  value: z.string().describe("Formatted for reading, such as: $4.2M or 1,284."),
  delta: z.string().nullable().describe("The change, with its period if it fits, such as: +12% this week. Null if unknown; never invent one."),
  direction: z.enum(["up", "down", "flat"]).nullable(),
  sentiment: z.enum(["good", "bad", "neutral"]).nullable().describe("Whether the change is good news. A price rise can be bad."),
  icon: z.enum(WIDGET_ICONS).nullable().describe("An icon for this figure, shown on chips (inbox, digest, tiles), such as mail for Unread. Null if none fits."),
});

const dataSchema = z.object({
  headline: figureSchema.nullable().describe("The one number that matters most."),
  stats: z.array(figureSchema).describe("Up to 6 supporting figures. Empty if none."),
  series: z
    .object({ label: z.string(), points: z.array(z.object({ label: z.string().describe("Short, such as: Mon or Oct 3."), value: z.number() })) })
    .nullable()
    .describe("A trend over time, oldest first, with real points only. Charts need at least 3, and null is right when there's no history."),
  items: z
    .array(
      z.object({
        title: z.string().describe("A few words: cards have room for one short line."),
        subtitle: z.string().nullable().describe("A second line, such as an email's preview or an event's place. Shown where there's room."),
        meta: z.string().nullable().describe("A brief detail, such as a time (agenda needs one per event), a source or a forecast hour."),
        url: z.string().nullable().describe("A link to this item, only if the data has one."),
        icon: z.enum(WIDGET_ICONS).nullable(),
        value: z.string().nullable().describe("This row's number, such as $96,428 or 1.24M or 72°. Needed by the rows and forecast forms."),
        delta: z.string().nullable().describe("This row's change, such as +2.8%. Null if unknown; never invent one."),
        direction: z.enum(["up", "down", "flat"]).nullable(),
        sentiment: z.enum(["good", "bad", "neutral"]).nullable().describe("Whether the change or status is good news. Colors the delta and status badge."),
        status: z.string().nullable().describe("A one-word badge, such as Active, Idle or Failed. Needed by the activity form."),
        done: z.boolean().nullable().describe("For to-dos only: whether it's done. Needed by the checklist form. Null for anything else."),
        trend: z.array(z.number()).nullable().describe("Real recent values for a tiny sparkline on this row, oldest first, 3 or more. Null if you don't have them."),
        logo: z.string().nullable().describe("A connected app's name if this row is about one, such as YouTube or Instagram. Its logo leads the row."),
      }),
    )
    .describe("Things to list, up to 12, most important first. Empty if none."),
  parts: z.array(z.object({ label: z.string(), value: z.number(), display: z.string().nullable().describe("How to print the value, such as: $1.2K.") })).describe("A whole split into shares, up to 5. Empty if none."),
  progress: z.object({ label: z.string(), value: z.number(), max: z.number(), caption: z.string().nullable() }).nullable().describe("Progress toward a goal."),
  goals: z
    .array(z.object({ label: z.string(), value: z.number(), max: z.number(), display: z.string().nullable().describe("How to print the value, such as: 7,842 or 42 min."), icon: z.enum(WIDGET_ICONS).nullable() }))
    .describe("Separate targets with their own limits, up to 4, such as steps, calories and minutes, or CPU, memory and storage. Empty if none."),
  note: z.string().nullable().describe("Cards don't show this, so leave it null."),
});

const designSchema = z.object({
  name: z.string().describe("Two or three words the user can tell apart, such as: Midnight pulse."),
  form: z
    .enum(WIDGET_FORMS)
    .describe(
      "The card's layout, chosen for what the data is. overview: a strip of 2-4 numbers with changes over an area chart, needs 2+ figures and series with 3+ points. rows: one row per thing with its logo or icon, value, change pill and sparkline, for social accounts, coins, stocks or clocks, needs 2+ items with value. checklist: a progress bar over to-dos with tick boxes, needs 2+ items with done. inbox: tinted count chips (Unread, Important) over the latest messages, needs 2+ figures and 2+ items. headlines: news with a big picture tile for the top story, needs 2+ items. activity: rows with an avatar, a status badge and a time, for agents, builds or people, needs 2+ items with status. agenda: a date block and colored events against their times, needs 2+ items with meta as the time, and a headline such as {label: Fri, value: 29, delta: Nov} for the date. forecast: the reading now with an illustration, over a strip of what's next (hours, days), needs a figure and 3+ items with value and meta. rings: concentric activity rings with a legend, needs 2+ goals. dials: a row of circular gauges, needs 2+ goals. meters: a labeled bar per goal, needs 2+ goals. donut: a total beside a donut and legend, needs parts. digest: a briefing as stacked cards with icons, needs 2+ items. number: one giant value, needs a figure. trend: a line or area running to the card's edges, needs series with 3+ points. bars: columns for separate periods, needs series with 3+ points. heat: a grid of shaded cells for daily activity, needs series with 7+ points. gauge: a dial, needs progress. waffle: a grid of squares filling up, best for counts such as 7 of 12, needs progress. ranking: horizontal bars, largest first, needs parts. split: one tall bar cut into shares, needs parts. tiles: separate tiles for 2 to 6 numbers with no chart, needs figures. feed: rows for an inbox or headlines, needs items. podium: big 1, 2, 3 for top lists, needs items. timeline: stops on a rail for events in order, needs items. scene: a big illustration with one number, for weather or a status, needs a figure and an illustration.",
    ),
  style: z
    .enum(WIDGET_STYLES)
    .describe(
      "How the card is dressed. clean: a white card with a soft shadow, a saturated icon tile and tinted chips, the default modern look. illustrated: a colorful gradient with a large illustration. pop: flat bright color, thick ink outline, a sticker-like illustration. glass: frosted pane over vivid blurred color. neon: dark card with glowing color. editorial: a clean white card, serif number, color band and an illustration. classic: a plain gradient card.",
    ),
  theme: z
    .enum(WIDGET_THEMES)
    .describe(
      "The color. Vivid: candy (pink to orange), galaxy (blue to magenta), lagoon (teal to blue). Bright: sunshine (yellow), peach, lime, bubblegum. Deep: ocean, midnight, aurora, forest, ember, graphite, dusk. Light and calm: sky, mint, lilac, sand, blush, paper. Pop, glass, neon and editorial use only the theme's hue.",
    ),
  icon: z.enum(WIDGET_ICONS).describe("Matches the subject."),
  illustration: z
    .enum(WIDGET_ILLUSTRATIONS)
    .nullable()
    .describe("The colorful picture that best matches the subject. Required for the scene form and the illustrated, pop and editorial styles, and shown small beside the title on any other form. Null for classic."),
  app_logo: z.string().nullable().describe("The connected app's name, if the data comes from one. Its logo replaces the icon."),
  pattern: z.enum(WIDGET_PATTERNS).describe("A quiet background graphic. glyph is a large faded copy of the icon."),
});

const refreshSchema = z.object({
  schedule: modelScheduleSchema.nullable().describe("When it updates. Null for the default, twice a day around 8 AM and 6 PM, which suits most widgets. Only go faster if they ask for near-live data."),
  brief: z.string().describe("Complete instructions for fetching the same data again with no memory of this chat: sites, apps, what to look up. Only what to fetch: never ask it to send or change anything."),
});

/** A widget's updates can't be one-time, since that would leave a card that silently stops. */
function widgetRule(refresh: { schedule: z.infer<typeof modelScheduleSchema> | null }, fallback: ScheduleRule | null, timezone: string): ScheduleRule | string {
  const seed = crypto.randomUUID();
  if (!refresh.schedule) return fallback ?? defaultWidgetRule(seed);
  const rule = ruleFromModel(refresh.schedule);
  if (!rule || rule.kind === "once") return "That schedule isn't usable for a widget, which needs to repeat.";
  return ruleProblem(rule, timezone, seed) ?? rule;
}

function toDesign(design: z.infer<typeof designSchema>): WidgetDesign {
  return {
    name: design.name.slice(0, 40),
    form: design.form,
    style: design.style,
    theme: design.theme,
    icon: design.icon,
    illustration: design.illustration,
    logo: (design.app_logo && findApp(design.app_logo)?.slug) || null,
    pattern: design.pattern,
  };
}

const failure = (code: string, message: string, next: string) => JSON.stringify({ ok: false, code, message, next });

/** What the model is told when rca-api won't take a proposal: the agent is full, the schedule has a problem, or it isn't saved. */
function proposalRefused(refused: ApiFailure, scheduleNext: string): string {
  if (refused.code === "limit_reached") return failure("too_many", "This agent has the most widgets it can have.", "Tell the user to delete a widget first.");
  if (refused.code === "bad_schedule") return failure("bad_schedule", refused.detail, scheduleNext);
  return failure("not_saved", userMessage(refused), "Tell the user it couldn't be saved right now, and offer to try again.");
}

/** The reason these designs can't go on a card, if there is one. */
function designProblem(designs: WidgetDesign[], data: WidgetData): string | undefined {
  const noArt = designs.findIndex((design) => (design.style && styleNeedsArt(design.style)) || design.form === "scene" ? !design.illustration : false);
  if (noArt !== -1) return failure("needs_illustration", `Design ${noArt + 1} needs an illustration.`, "Call again with an illustration that matches the subject.");
  const unfit = designs.findIndex((design) => !formFits(design.form!, data, { illustration: !!design.illustration }));
  if (unfit !== -1) return failure("wrong_form", `This data can't fill the ${designs[unfit].form} form in design ${unfit + 1}.`, `Forms this data fits: ${fittingForms(data, { illustration: true }).join(", ")}. Only add chart points that are real.`);
}

const lookKey = (form: WidgetForm | null | undefined, style: WidgetStyle | null | undefined) => `${form}/${style ?? "classic"}`;

/**
 * Keeps a new widget from looking like the ones already there. Each option has its own form, some are forms the user doesn't
 * have yet, and none repeats a form and style together. When the data leaves no other choice, repeating is allowed.
 */
async function varietyProblem(owner: Owner, designs: WidgetDesign[], data: WidgetData): Promise<string | undefined> {
  const possible = fittingForms(data, { illustration: designs.some((design) => design.illustration) });
  const chosen = designs.map((design) => design.form!);
  const possibleFamilies = new Set(possible.map((form) => FORM_FAMILY[form]));
  const chosenFamilies = new Set(chosen.map((form) => FORM_FAMILY[form]));
  if (chosenFamilies.size < chosen.length && possibleFamilies.size >= chosen.length) {
    const families = [...possibleFamilies].map((family) => `${family} (${possible.filter((form) => FORM_FAMILY[form] === family).join(", ")})`);
    return failure("too_similar", "Two designs use the same kind of layout, so they'd look alike.", `Give each design a form from a different family. Families this data fits: ${families.join("; ")}.`);
  }
  if (new Set(chosen).size < chosen.length && possible.length > 1) return failure("too_similar", "Two designs use the same form, so one is only a recolor.", `Give each design its own form, and show fewer designs if the data doesn't suit more. Forms this data fits: ${possible.join(", ")}.`);

  const existing = (await listWidgets(owner.auth, {})).map((row) => ({ form: resolveWidgetForm(row.design, row.data), style: row.design.style }));
  const usedForms = new Set(existing.map((widget) => widget.form));
  const unusedForms = possible.filter((form) => !usedForms.has(form));
  // At least half, so the form that suits the data best can stay even if it's in use.
  const required = Math.min(Math.ceil(designs.length / 2), unusedForms.length);
  if (chosen.filter((form) => unusedForms.includes(form)).length < required) {
    return failure("repeats_dashboard", "These designs repeat forms the user already has on their dashboard.", `Include at least ${required} of these forms the user doesn't have yet: ${unusedForms.join(", ")}. Keep a form that suits the data best alongside them, even if it's already used, with a different style. Show 2 to ${MAX_PROPOSED_DESIGNS} designs.`);
  }

  const usedLooks = new Set(existing.map((widget) => lookKey(widget.form, widget.style)));
  const repeat = designs.find((design) => usedLooks.has(lookKey(design.form, design.style)));
  const hasOtherLook = possible.some((form) => WIDGET_STYLES.some((style) => !usedLooks.has(lookKey(form, style))));
  if (repeat && hasOtherLook) return failure("repeats_dashboard", `The ${repeat.form} form in the ${repeat.style ?? "classic"} style is already on the user's dashboard.`, "Change that design's form or style.");
}

/** What the user is asked about, what they compare, and the way to put newer data on a widget from the chat. */
export function createWidgetTools({
  owner,
  guard,
  priorPrivateData,
  timezone,
  emit,
}: {
  owner: Owner;
  guard: BrowserGuard;
  priorPrivateData: boolean;
  timezone: string;
  emit: (event: AgentRunEvent) => void;
}) {
  // History can hold what an earlier reply read from an app, and it's that reply that usually leads here.
  const isPrivate = () => guard.onPrivateData || priorPrivateData;

  const offerWidget = tool({
    name: "offer_widget",
    description:
      "Ask the user whether they want a live dashboard widget for what you're telling them. Shows a card with Yes and No buttons under your answer. Call it just before you write your answer, because writing your answer ends your turn.",
    parameters: z.object({
      title: z.string().describe("What the widget would show, in a few words, such as: Bitcoin price."),
      reason: z.string().describe("One short sentence on why it would help, such as: It would keep today's price and the weekly trend in view."),
    }),
    execute: async ({ title, reason }) => {
      emit({ type: "widget_offer", title: title.slice(0, 80), reason: reason.slice(0, 240) });
      return JSON.stringify({ ok: true, next: "The card will appear under your answer. Now write your full answer as usual, without mentioning the card or the widget." });
    },
  });

  const proposeDesigns = tool({
    name: "propose_widget_designs",
    description:
      "Show the user up to four designs for a new widget, each with its own form and style, drawn with its real data, so they can pick one. Call it when they've said yes to a widget or asked for one. Once they pick, the widget is added to their dashboard.",
    parameters: z.object({
      title: z.string().describe("The widget's heading, short enough for a small card: under 30 characters."),
      subtitle: z.string().nullable(),
      data: dataSchema,
      designs: z.array(designSchema).describe("Up to four designs, each a different layout (form from a different family where the data allows), style and theme. The first is the form that suits this data best."),
      // Required, with only its schedule nullable: as a nullable field, models set the whole thing to null to mean "the default schedule", and the widget went stale.
      refresh: refreshSchema.describe("The scheduled task that keeps this widget current. Always fill in the brief, unless the data can never change, and only then leave it empty."),
    }),
    execute: async ({ title, subtitle, data: rawData, designs: rawDesigns, refresh }) => {
      const data = cleanWidgetData(rawData);
      if (!dataHasContent(data)) return failure("no_data", "The widget has no data to show.", "Get the real data first. Never make up values.");
      if (rawDesigns.length < 2 || rawDesigns.length > MAX_PROPOSED_DESIGNS) return failure("wrong_count", `There must be 2 to ${MAX_PROPOSED_DESIGNS} designs.`, "Call again with that many, each with its own form where the data allows it.");

      const designs = rawDesigns.map(toDesign);
      if (new Set(designs.map(({ style }) => style)).size < designs.length) return failure("too_similar", "Two designs use the same style.", "Call again with a different style on each one.");
      if (new Set(designs.map(({ theme }) => theme)).size < designs.length) return failure("too_similar", "Two designs use the same theme.", "Call again with a different theme on each one.");
      const problem = designProblem(designs, data) ?? (await varietyProblem(owner, designs, data));
      if (problem) return problem;

      const refreshBrief = refresh.brief.trim().slice(0, 4_000) || null;
      const schedule = refreshBrief ? widgetRule(refresh, null, timezone) : null;
      if (typeof schedule === "string") return failure("bad_schedule", schedule, "Call again with a repeating schedule, or null for the default.");
      const proposal = {
        title: title.slice(0, 60),
        subtitle: subtitle?.slice(0, 120) || null,
        data,
        designs,
        schedule,
      };
      const saved = await proposeWidget(owner.auth, owner.agentId, { ...proposal, refreshBrief, timezone, isPrivate: isPrivate() });
      if (!saved.ok) return proposalRefused(saved, "Call again with a repeating schedule, or null for the default.");
      emit({ type: "widget_designs", proposal: { id: saved.data.id, ...proposal } });
      return JSON.stringify({ ok: true, next: "The user can see the designs and picks one on the card. Say in one short sentence that they can pick, then end your reply. It isn't added until they pick." });
    },
  });

  const updateData = tool({
    name: "update_widget_data",
    description: "Put newer real values you've just fetched on one of the user's widgets. Send only the fields you have new values for, with null or an empty list for the rest, and those keep what they show now. Its design stays the same.",
    parameters: z.object({ widget_id: z.string(), data: dataSchema }),
    execute: async ({ widget_id, data: rawData }) => {
      const widget = await getWidget(owner.auth, widget_id);
      if (!widget?.design || widget.agentId !== owner.agentId) return failure("not_found", "That widget doesn't exist.", "Use an id from your list of widgets.");
      const data = cleanWidgetData(rawData);
      if (!dataHasContent(data)) return failure("no_data", "The update has no data in it.", "Send the values you fetched.");
      const saved = await writeWidgetData(owner.auth, widget.id, mergeWidgetData(widget.data, data), { isPrivate: isPrivate() || widget.privateData, appendSeries: false });
      if (!saved) return failure("not_found", "That widget doesn't exist.", "Use an id from your list of widgets.");
      emit({ type: "widget_updated", widgetId: widget.id });
      return JSON.stringify({ ok: true, next: "The widget now shows this. Don't mention it unless they asked." });
    },
  });

  const proposeEdit = tool({
    name: "propose_widget_edit",
    description:
      "Change one of the user's existing widgets: its look, form, title, what it shows or how it updates. The user sees the result on a card and nothing changes until they press Apply. Its size and place on the dashboard stay. Use null or an empty list for anything that should stay as it is.",
    parameters: z.object({
      widget_id: z.string(),
      title: z.string().nullable().describe("A new heading, under 30 characters. Null to keep it."),
      subtitle: z.string().nullable().describe("A new subtitle. Null to keep it."),
      data: dataSchema.nullable().describe("New real values. Null to keep what it shows."),
      replace_data: z.boolean().describe("True if the widget now tracks something else, so none of its old values should stay. False to send only the fields that change."),
      designs: z
        .array(designSchema)
        .describe(`New looks. Empty to keep the current one. One for a specific change, such as a new color or a chart instead of a number: keep the current look's other choices. Up to ${MAX_PROPOSED_DESIGNS} if they want to see options.`),
      refresh: refreshSchema.nullable().describe("A new schedule, if it should update differently or from somewhere else. Null to keep it."),
    }),
    execute: async ({ widget_id, title, subtitle, data: rawData, replace_data, designs: rawDesigns, refresh }) => {
      const widget = await getWidget(owner.auth, widget_id);
      if (!widget?.design || widget.agentId !== owner.agentId || widget.status !== "active") return failure("not_found", "That widget doesn't exist.", "Use an id from your list of widgets.");
      if (rawDesigns.length > MAX_PROPOSED_DESIGNS) return failure("wrong_count", `There can be at most ${MAX_PROPOSED_DESIGNS} designs.`, `Call again with ${MAX_PROPOSED_DESIGNS} or fewer.`);

      const cleaned = rawData && cleanWidgetData(rawData);
      if (cleaned && !dataHasContent(cleaned)) return failure("no_data", "The new data is empty.", "Get the real values, or send null to keep what it shows.");
      const data = cleaned ? (replace_data ? cleaned : mergeWidgetData(widget.data, cleaned)) : widget.data;

      const designs = rawDesigns.length > 0 ? rawDesigns.map(toDesign) : [widget.design];
      if (new Set(designs.map(({ form, style, theme }) => `${form}:${style}:${theme}`)).size < designs.length) return failure("too_similar", "Two of the designs are the same.", "Call again with each one different.");
      // The current look can stay whatever the data does, because a card falls back to a form that fits.
      const problem = rawDesigns.length > 0 ? designProblem(designs, data) : undefined;
      if (problem) return problem;

      const newTitle = title?.trim().slice(0, 60) || null;
      const newSubtitle = subtitle?.trim().slice(0, 120) || null;
      const brief = refresh?.brief.trim().slice(0, 4_000) || null;
      const schedule = refresh ? widgetRule(refresh, widget.schedule, timezone) : null;
      if (typeof schedule === "string") return failure("bad_schedule", schedule, "Call again with a repeating schedule, or null to keep the current one.");

      const fields: WidgetEditField[] = [];
      const changes: string[] = [];
      if (rawDesigns.length > 0) {
        fields.push("design");
        changes.push(rawDesigns.length === 1 ? `New look: ${designs[0].name}` : "A new look, from these options");
      }
      if (newTitle && newTitle !== widget.title) {
        fields.push("title");
        changes.push(`New title: ${newTitle}`);
      }
      if (newSubtitle && newSubtitle !== widget.subtitle) {
        fields.push("subtitle");
        changes.push(`New subtitle: ${newSubtitle}`);
      }
      if (cleaned) {
        fields.push("data");
        changes.push(replace_data ? "New data, replacing what it shows now" : "Updated data");
      }
      if (schedule && brief) {
        fields.push("schedule");
        // Scheduled runs act on this with nobody watching, so the user reads it before accepting it.
        changes.push(`Updates: ${describeRule(schedule)}. Each update will: ${brief}`);
      }
      if (fields.length === 0) return failure("no_change", "This doesn't change anything.", "Send what should be different.");

      const proposal = {
        title: newTitle ?? widget.title,
        subtitle: newSubtitle ?? widget.subtitle,
        data,
        designs,
        schedule: schedule && brief ? schedule : widget.refreshBrief ? widget.schedule : null,
      };
      const saved = await proposeWidget(owner.auth, owner.agentId, {
        ...proposal,
        refreshBrief: brief,
        timezone,
        isPrivate: isPrivate() || widget.privateData || widget.privateBrief,
        edit: { widgetId: widget.id, fields },
      });
      if (!saved.ok) return proposalRefused(saved, "Call again with a repeating schedule, or null to keep the current one.");
      emit({ type: "widget_designs", proposal: { id: saved.data.id, ...proposal, edit: { widgetId: widget.id, changes } } });
      return JSON.stringify({ ok: true, next: "The user can see the change on the card and presses Apply to accept it. Say in one short sentence that it's ready to review, then end your reply. Nothing has changed until they do." });
    },
  });

  return [offerWidget, proposeDesigns, updateData, proposeEdit];
}

/** The only way a background update can write anything. It's tied to one widget when the run starts, so the model can't aim it elsewhere. */
export function createWidgetUpdateTool({ widgetId, auth, guard, emit }: { widgetId: string; auth: ApiAuth; guard: BrowserGuard; emit: (event: AgentRunEvent) => void }) {
  return tool({
    name: "update_widget_data",
    description: "Save the fresh data for the widget you're updating. Send what you could read from the source, with null or an empty list for the rest, and those keep what they show now. Its design stays the same.",
    parameters: z.object({
      data: dataSchema,
      append_to_chart: z.boolean().describe("True if `series` holds only new points to add to the chart's history, such as today's value. False if it holds the full history."),
    }),
    execute: async ({ data: rawData, append_to_chart }) => {
      const widget = await getWidget(auth, widgetId);
      if (!widget?.design) return failure("not_found", "This widget was deleted.", "Stop here. There's nothing left to update.");

      const data = cleanWidgetData(rawData, { minPoints: append_to_chart ? 1 : 2 });
      if (!dataHasContent(data)) return failure("no_data", "The update has no data in it.", "Get the real values. If you can't, don't call this, and say why.");

      // A source can be missing one field today, and asking for it anyway is how charts end up padded with made-up points.
      const saved = await writeWidgetData(auth, widget.id, mergeWidgetData(widget.data, data), { isPrivate: guard.onPrivateData, appendSeries: append_to_chart });
      if (!saved) return failure("not_found", "This widget was deleted.", "Stop here. There's nothing left to update.");
      emit({ type: "widget_updated", widgetId: widget.id });
      return JSON.stringify({ ok: true, next: "Saved. Finish with one short line." });
    },
  });
}
