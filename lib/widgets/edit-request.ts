/** Turning "Edit with AI" into a chat message, and carrying it from the dashboard to the agent's chat. Client-safe. */

type EditMessage = { content: string; display: string };

const storageKey = (agentId: string) => `widget-edit:${agentId}`;

export function widgetEditMessage(widget: { id: string; title: string }, request: string): EditMessage {
  return {
    content: `Please change my widget "${widget.title}" (id ${widget.id}): ${request}\n\n[I asked with the widget's Edit with AI button. Use propose_widget_edit, so I can review the change on a card.]`,
    display: `Edit "${widget.title}": ${request}`.slice(0, 1_000),
  };
}

export function handOffWidgetEdit(widget: { id: string; agentId: string; title: string }, request: string) {
  try {
    sessionStorage.setItem(storageKey(widget.agentId), JSON.stringify(widgetEditMessage(widget, request)));
  } catch {
    // Storage can be blocked. The chat still opens, and they can ask there.
  }
}

/** Reads the waiting edit and clears it, so a reload can't send it twice. */
export function takeWidgetEdit(agentId: string): EditMessage | undefined {
  try {
    const raw = sessionStorage.getItem(storageKey(agentId));
    if (!raw) return undefined;
    sessionStorage.removeItem(storageKey(agentId));
    return JSON.parse(raw) as EditMessage;
  } catch {
    return undefined;
  }
}
