/** The apps people can connect. Safe to import anywhere. `slug` is the Composio toolkit slug. */

export type AppCategory = "Email & calendar" | "Docs & files" | "Team chat" | "Projects & code" | "Sales & data" | "Meetings & design" | "Social media";

export type AppInfo = {
  slug: string;
  name: string;
  category: AppCategory;
  description: string;
  /** What an agent can do once it's connected, in plain words. */
  capabilities: string[];
};

export const APP_CATEGORIES: AppCategory[] = [
  "Email & calendar",
  "Docs & files",
  "Team chat",
  "Projects & code",
  "Sales & data",
  "Meetings & design",
  "Social media",
];

/** Every app here has Composio-managed sign-in, so people can connect it without any setup on our side. */
export const APPS: AppInfo[] = [
  {
    slug: "gmail",
    name: "Gmail",
    category: "Email & calendar",
    description: "Read, search, draft and send email.",
    capabilities: ["Find and summarize emails", "Draft replies", "Send email and manage labels"],
  },
  {
    slug: "outlook",
    name: "Outlook",
    category: "Email & calendar",
    description: "Work with Microsoft email and calendar.",
    capabilities: ["Find and summarize emails", "Send and reply to email", "Check and create events"],
  },
  {
    slug: "googlecalendar",
    name: "Google Calendar",
    category: "Email & calendar",
    description: "Check your schedule and manage events.",
    capabilities: ["See what's coming up", "Find free time", "Create and update events"],
  },
  {
    slug: "googledrive",
    name: "Google Drive",
    category: "Docs & files",
    description: "Find, organize and share files.",
    capabilities: ["Search files and folders", "Read file details", "Upload, move and share files"],
  },
  {
    slug: "googledocs",
    name: "Google Docs",
    category: "Docs & files",
    description: "Read and write documents.",
    capabilities: ["Read and summarize documents", "Create new documents", "Add to existing documents"],
  },
  {
    slug: "googlesheets",
    name: "Google Sheets",
    category: "Docs & files",
    description: "Look up and update spreadsheet data.",
    capabilities: ["Read rows and ranges", "Add and update rows", "Create new spreadsheets"],
  },
  {
    slug: "notion",
    name: "Notion",
    category: "Docs & files",
    description: "Search pages and manage databases.",
    capabilities: ["Search and read pages", "Query databases", "Create and update pages"],
  },
  {
    slug: "dropbox",
    name: "Dropbox",
    category: "Docs & files",
    description: "Find and organize your cloud files.",
    capabilities: ["Search files and folders", "Read file details", "Move and organize files"],
  },
  {
    slug: "slack",
    name: "Slack",
    category: "Team chat",
    description: "Catch up on channels and send messages.",
    capabilities: ["Search messages and channels", "Summarize conversations", "Post messages"],
  },
  {
    slug: "discord",
    name: "Discord",
    category: "Team chat",
    description: "See your servers and profile.",
    capabilities: ["List your servers", "Read your profile details", "Look up server information"],
  },
  {
    slug: "github",
    name: "GitHub",
    category: "Projects & code",
    description: "Work with repositories, issues and pull requests.",
    capabilities: ["Review issues and pull requests", "Search repositories", "Open and comment on issues"],
  },
  {
    slug: "linear",
    name: "Linear",
    category: "Projects & code",
    description: "Track and update issues and projects.",
    capabilities: ["Find issues and projects", "Create issues", "Update status and owners"],
  },
  {
    slug: "jira",
    name: "Jira",
    category: "Projects & code",
    description: "Manage tickets, sprints and boards.",
    capabilities: ["Search tickets", "Create and update tickets", "Add comments"],
  },
  {
    slug: "asana",
    name: "Asana",
    category: "Projects & code",
    description: "Plan projects and keep tasks moving.",
    capabilities: ["See tasks and projects", "Create tasks", "Update due dates and owners"],
  },
  {
    slug: "trello",
    name: "Trello",
    category: "Projects & code",
    description: "Organize boards, lists and cards.",
    capabilities: ["See boards and cards", "Create cards", "Move cards between lists"],
  },
  {
    slug: "hubspot",
    name: "HubSpot",
    category: "Sales & data",
    description: "Manage contacts, companies and deals.",
    capabilities: ["Look up contacts and deals", "Create and update records", "Review your pipeline"],
  },
  {
    slug: "salesforce",
    name: "Salesforce",
    category: "Sales & data",
    description: "Work with leads, accounts and opportunities.",
    capabilities: ["Look up leads and accounts", "Create and update records", "Review opportunities"],
  },
  {
    slug: "airtable",
    name: "Airtable",
    category: "Sales & data",
    description: "Query and update your bases.",
    capabilities: ["Search records", "Create and update records", "Review bases and tables"],
  },
  {
    slug: "zoom",
    name: "Zoom",
    category: "Meetings & design",
    description: "Schedule meetings and check recordings.",
    capabilities: ["List upcoming meetings", "Schedule meetings", "Find recordings"],
  },
  {
    slug: "figma",
    name: "Figma",
    category: "Meetings & design",
    description: "Look through design files and comments.",
    capabilities: ["Read file details", "See comments", "Add comments"],
  },
  {
    slug: "linkedin",
    name: "LinkedIn",
    category: "Social media",
    description: "Share posts from your profile.",
    capabilities: ["Read your profile details", "Look up company pages", "Publish and delete posts"],
  },
  {
    slug: "reddit",
    name: "Reddit",
    category: "Social media",
    description: "Search communities, read threads and post.",
    capabilities: ["Search posts across subreddits", "Read posts and comments", "Post, comment and edit"],
  },
  {
    slug: "instagram",
    name: "Instagram",
    category: "Social media",
    description: "Publish posts and handle comments and messages. Business and Creator accounts only.",
    capabilities: ["See your posts and insights", "Publish photo, video and carousel posts", "Reply to comments and messages"],
  },
  {
    slug: "facebook",
    name: "Facebook",
    category: "Social media",
    description: "Manage your Facebook Pages.",
    capabilities: ["See posts, comments and Page insights", "Publish and schedule posts", "Reply to comments and messages"],
  },
  {
    slug: "youtube",
    name: "YouTube",
    category: "Social media",
    description: "Track your channel and manage videos.",
    capabilities: ["Check channel and video stats", "Search videos and read captions", "Upload and update videos"],
  },
  {
    slug: "pinterest",
    name: "Pinterest",
    category: "Social media",
    description: "Manage boards and pins and follow trends.",
    capabilities: ["See boards, pins and analytics", "Look up trending topics", "Create and update pins and boards"],
  },
];

const APPS_BY_SLUG = new Map(APPS.map((app) => [app.slug, app]));

export const APP_SLUGS = APPS.map((app) => app.slug);

export const getApp = (slug: string): AppInfo | undefined => APPS_BY_SLUG.get(slug);

/** Accepts whatever a model might write, such as "Google Calendar" or "GMAIL". */
export function findApp(nameOrSlug: string): AppInfo | undefined {
  const key = nameOrSlug.toLowerCase().replace(/[^a-z0-9]/g, "");
  return APPS.find((app) => app.slug === key || app.name.toLowerCase().replace(/[^a-z0-9]/g, "") === key);
}

export const appLogoUrl = (slug: string) => `https://logos.composio.dev/api/${slug}`;

/** Which app a tool belongs to, by its prefix: GMAIL_SEND_EMAIL belongs to Gmail. */
export function appForAction(actionSlug: string): AppInfo | undefined {
  const upper = actionSlug.toUpperCase();
  return APPS.find((app) => upper.startsWith(`${app.slug.toUpperCase()}_`));
}

/** GMAIL_FETCH_EMAILS becomes "Fetch emails". */
export function actionLabel(actionSlug: string): string {
  const app = appForAction(actionSlug);
  const words = (app ? actionSlug.slice(app.slug.length + 1) : actionSlug).replace(/_/g, " ").toLowerCase().trim();
  return words ? words[0].toUpperCase() + words.slice(1) : actionSlug;
}

/** A connection as the browser sees it. Only "connected" means the agent can use the app. */
export type AppConnectionStatus = "connected" | "expired" | "not_connected";

export type AppConnection = { slug: string; status: AppConnectionStatus; connectedAt: string | null };
