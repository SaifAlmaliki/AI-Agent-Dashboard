"use client";

import { useEffect, useRef, useState, type FormEvent, type KeyboardEvent, type ReactNode } from "react";
import { ArrowUp, CalendarClock, ChevronDown, FileText, Globe, LoaderCircle, LogIn, Paperclip, SquarePen, Wrench, X } from "lucide-react";
import { AgentAvatar } from "@/components/dashboard/agent-avatar";
import { DeleteAgentButton } from "@/components/dashboard/delete-agent-button";
import { fetchAgentTasks, isTaskActive } from "@/components/dashboard/background-tasks";
import { BrowserLoginDialog } from "@/components/dashboard/browser-login-dialog";
import { AppApprovalCard, AppConnectCard, PastConnectCard, ResultCardView, UnreadableCardNote } from "@/components/dashboard/chat-cards";
import { ScheduleCard } from "@/components/schedules/schedule-card";
import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
} from "@/components/ui/alert-dialog";
import { Button } from "@/components/ui/button";
import { useWidgets } from "@/components/widgets/use-widgets";
import { CHAT_FILE_ACCEPT, chatFileProblem } from "@/lib/chat-files";
import { WidgetDesignsCard, WidgetOfferCard } from "@/components/widgets/widget-chat-cards";
import { WidgetStrip } from "@/components/widgets/widget-strip";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuRadioGroup,
  DropdownMenuRadioItem,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { Bubble, BubbleContent } from "@/components/ui/bubble";
import {
  InputGroup,
  InputGroupAddon,
  InputGroupButton,
  InputGroupText,
  InputGroupTextarea,
} from "@/components/ui/input-group";
import { Message, MessageAvatar, MessageContent } from "@/components/ui/message";
import {
  MessageScroller,
  MessageScrollerButton,
  MessageScrollerContent,
  MessageScrollerItem,
  MessageScrollerProvider,
  MessageScrollerViewport,
  useMessageScroller,
} from "@/components/ui/message-scroller";
import {
  applyRunEvent,
  type ChatCard,
  EMPTY_REPLY,
  taskMessageText,
  type AgentStreamEvent,
  type ChatMessageView,
  type LoginRequest,
  type MessagePage,
} from "@/lib/agent-runtime/protocol";
import { cn } from "@/lib/utils";
import { takeWidgetEdit, widgetEditMessage } from "@/lib/widgets/edit-request";
import type { WidgetRecord } from "@/lib/widgets/spec";

const SCHEDULE_OPTIONS = [
  { value: "now", label: "Run now", note: "" },
  { value: "daily", label: "Every day", note: "every day" },
  { value: "weekly", label: "Every week", note: "every week" },
];

type AgentIdentity = { id: string; name: string; avatar: string; color: string };

type ChatMessage = Omit<ChatMessageView, "attachments" | "steps" | "logins" | "cards" | "failed"> &
  Partial<ChatMessageView> & {
    /** From an earlier visit, and no longer the end of the conversation, so its sign-in and Connect prompts are over. */
    past?: boolean;
  };

/** Saved messages, with all of them past except the very last, which may still be waiting on the user. */
function fromHistory(messages: ChatMessageView[], { keepLast }: { keepLast: boolean }): ChatMessage[] {
  return messages.map((message, index) => ({ ...message, past: !(keepLast && index === messages.length - 1) }));
}

async function fetchMessagePage(agentId: string, before?: number): Promise<MessagePage | undefined> {
  const query = before === undefined ? "" : `?before=${before}`;
  const response = await fetch(`/api/agents/${agentId}/messages${query}`, { cache: "no-store" }).catch(() => undefined);
  return response?.ok ? response.json() : undefined;
}

type PendingTask = { id: string; title: string };

const TASK_POLL_MS = 5_000;
/** How close to the top scrolling has to get before older messages load. */
const LOAD_OLDER_WITHIN_PX = 200;

const hostOf = (url: string) => {
  try {
    return new URL(url).hostname.replace(/^www\./, "");
  } catch {
    return url;
  }
};

/** Calls the agent and passes each event from its stream to `onEvent`. Throws if the request itself fails. */
async function streamAgentReply(
  agentId: string,
  message: {
    content: string;
    attachments: string[];
    files?: { name: string; data: string }[];
    display?: string;
    useBrowser: boolean;
    timezone: string;
  },
  signal: AbortSignal,
  onEvent: (event: AgentStreamEvent) => void,
) {
  const response = await fetch(`/api/agents/${agentId}/chat`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(message),
    signal,
  });
  if (!response.ok || !response.body) {
    const body: { error?: string } = await response.json().catch(() => ({}));
    throw new Error(body.error ?? "The agent couldn't reply. Please try again.");
  }

  const reader = response.body.pipeThrough(new TextDecoderStream()).getReader();
  let buffer = "";
  while (true) {
    const { value, done } = await reader.read();
    if (done) break;
    buffer += value;
    const lines = buffer.split("\n");
    buffer = lines.pop() ?? "";
    for (const line of lines) if (line) onEvent(JSON.parse(line));
  }
}

type AgentChatProps = {
  agent: AgentIdentity;
  modelName: string;
  history: MessagePage;
  widgets: WidgetRecord[];
  /** Extra controls for the left of the chat's top bar (the panel's sheet trigger on small screens). */
  toolbar?: ReactNode;
};

export function AgentChat({ widgets, ...props }: AgentChatProps) {
  return (
    <MessageScrollerProvider autoScroll>
      <AgentChatBody {...props} initialWidgets={widgets} />
    </MessageScrollerProvider>
  );
}

function AgentChatBody({ agent, modelName, history, initialWidgets, toolbar }: Omit<AgentChatProps, "widgets"> & { initialWidgets: WidgetRecord[] }) {
  const { scrollToEnd } = useMessageScroller();
  const { widgets, setSize, remove, refresh, add: addWidget, reload: reloadWidgets } = useWidgets({ agentId: agent.id }, initialWidgets);
  const [messages, setMessages] = useState<ChatMessage[]>(() => fromHistory(history.messages, { keepLast: true }));
  /** Where the next older page starts. Null once the start of the conversation is on screen. */
  const [olderCursor, setOlderCursor] = useState(history.nextCursor);
  const [loadingOlder, setLoadingOlder] = useState(false);
  const [olderFailed, setOlderFailed] = useState(false);
  /** Set once the user sends or pages, after which a late refresh of the first page must not replace the list. */
  const touched = useRef(false);
  const loadingOlderRef = useRef(false);
  const [replying, setReplying] = useState(false);
  /** True until the first words of the reply arrive. */
  const [waiting, setWaiting] = useState(false);
  const nextId = useRef(0);
  const activeRequest = useRef<AbortController>(undefined);
  const [useBrowser, setUseBrowser] = useState(true);
  const [login, setLogin] = useState<LoginRequest>();
  const [pendingTasks, setPendingTasks] = useState<PendingTask[]>([]);
  const newId = () => `local-${nextId.current++}`;

  useEffect(() => () => activeRequest.current?.abort(), []);

  // The router can restore an old copy of this page on Back, so the history it passed in may be out of date.
  useEffect(() => {
    void fetchMessagePage(agent.id).then((page) => {
      if (!page || touched.current) return;
      setMessages(fromHistory(page.messages, { keepLast: true }));
      setOlderCursor(page.nextCursor);
    });
  }, [agent.id]);

  // Tasks keep running after the user leaves, so pick up the ones still going.
  useEffect(() => {
    void fetchAgentTasks(agent.id).then((tasks) => {
      const active = tasks?.filter(isTaskActive).map(({ id, title }) => ({ id, title })) ?? [];
      setPendingTasks((current) => [...current, ...active.filter((task) => !current.some(({ id }) => id === task.id))]);
    });
  }, [agent.id]);

  async function loadOlder() {
    if (olderCursor === null || loadingOlderRef.current) return;
    touched.current = true;
    loadingOlderRef.current = true;
    setLoadingOlder(true);
    const page = await fetchMessagePage(agent.id, olderCursor);
    if (page) {
      setMessages((current) => [...fromHistory(page.messages, { keepLast: false }), ...current]);
      setOlderCursor(page.nextCursor);
    }
    setOlderFailed(!page);
    setLoadingOlder(false);
    loadingOlderRef.current = false;
  }

  // Shows a task's result in the chat as soon as it finishes.
  const hasPendingTasks = pendingTasks.length > 0;
  useEffect(() => {
    if (!hasPendingTasks) return;
    const timer = setInterval(async () => {
      const tasks = await fetchAgentTasks(agent.id);
      if (!tasks) return;
      const finished = tasks.filter((task) => !isTaskActive(task));
      setPendingTasks((current) => {
        const done = current.filter((pending) => finished.some((task) => task.id === pending.id));
        if (done.length === 0) return current;
        // The server has saved this to the conversation too, so this only shows it without a reload.
        const results = done.map((pending) => {
          const task = finished.find(({ id }) => id === pending.id)!;
          return { id: `task-${task.id}`, role: "agent" as const, content: taskMessageText(task), failed: !!task.error };
        });
        setMessages((prev) => [...prev, ...results.filter((result) => !prev.some(({ id }) => id === result.id))]);
        return current.filter((pending) => !done.includes(pending));
      });
    }, TASK_POLL_MS);
    return () => clearInterval(timer);
    // Depends only on whether any task is pending, because each tick reads the latest list itself.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [agent.id, hasPendingTasks]);

  async function send(content: string, files: { name: string; data: string }[] = [], display?: string) {
    touched.current = true;
    const attachments = files.map((file) => file.name);
    const userMessage: ChatMessage = { id: newId(), role: "user", content, attachments, display };
    const replyId = newId();

    const controller = new AbortController();
    activeRequest.current = controller;
    setMessages((prev) => [...prev, userMessage]);
    setReplying(true);
    setWaiting(true);
    scrollToEnd();

    let reply = EMPTY_REPLY;
    const showReply = () => {
      const { content, steps, logins, cards } = reply;
      setMessages((prev) =>
        prev.some((message) => message.id === replyId)
          ? prev.map((message) => (message.id === replyId ? { ...message, content, steps, logins, cards } : message))
          : [...prev, { id: replyId, role: "agent", content, steps, logins, cards }],
      );
    };
    const showFailure = (message: string) => {
      setMessages((prev) => [...prev, { id: newId(), role: "agent", content: message, failed: true }]);
    };

    try {
      let finished = false;
      const timezone = Intl.DateTimeFormat().resolvedOptions().timeZone;
      await streamAgentReply(agent.id, { content, attachments, files, display, useBrowser, timezone }, controller.signal, (event) => {
        if (event.type === "error") {
          finished = true;
          showFailure(event.message);
        } else if (event.type === "done") {
          finished = true;
        } else if (event.type === "task_started") {
          setPendingTasks((current) => [...current, { id: event.taskId, title: event.title }]);
        } else if (event.type === "widget_updated") {
          void reloadWidgets();
        } else {
          reply = applyRunEvent(reply, event);
          if (event.type === "text") setWaiting(false);
          if (event.type === "tool") setWaiting(true);
          showReply();
        }
      });
      if (!finished) showFailure("The connection dropped before the reply finished. Please try again.");
    } catch (err) {
      if (controller.signal.aborted) return;
      showFailure(err instanceof Error ? err.message : "The agent couldn't reply. Please try again.");
    }
    setReplying(false);
    setWaiting(false);
  }

  /**
   * Cards continue the chat by adding to this queue, never by calling `send`. A card's callback can come from an
   * older render, and that render's `send` would use old messages. The effect always has the current ones.
   */
  const [queued, setQueued] = useState<{ content: string; display?: string }[]>([]);
  const continueChat = (content: string, display?: string) => setQueued((current) => [...current, { content, display }]);
  useEffect(() => {
    if (replying || queued.length === 0) return;
    const [next, ...rest] = queued;
    setQueued(rest);
    void send(next.content, [], next.display);
    // Runs when a reply ends or something joins the queue. `send` changes every render and doesn't affect when that is.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [replying, queued]);

  // "Edit with AI" on the dashboard brought the user here. It's read once and never comes from the URL, so a link can't send a message.
  useEffect(() => {
    const pending = takeWidgetEdit(agent.id);
    if (pending) continueChat(pending.content, pending.display);
  }, [agent.id]);

  const editWidget = (widget: WidgetRecord, request: string) => {
    const { content, display } = widgetEditMessage(widget, request);
    continueChat(content, display);
  };

  const [confirmingNewChat, setConfirmingNewChat] = useState(false);
  const [clearing, setClearing] = useState(false);
  const [clearError, setClearError] = useState<string>();

  /** Deletes the saved conversation so the agent starts fresh. Widgets, schedules and background tasks stay. */
  async function startNewChat() {
    setClearing(true);
    setClearError(undefined);
    const response = await fetch(`/api/agents/${agent.id}/messages`, { method: "DELETE" }).catch(() => undefined);
    setClearing(false);
    if (!response?.ok) {
      const body: { error?: string } = (await response?.json().catch(() => ({}))) ?? {};
      setClearError(body.error ?? "Couldn't start a new chat. Please try again.");
      return;
    }
    touched.current = true;
    setQueued([]);
    setLogin(undefined);
    setMessages([]);
    setOlderCursor(null);
    setOlderFailed(false);
    setConfirmingNewChat(false);
  }

  return (
    <div className="flex min-h-0 min-w-0 flex-1 flex-col">
      <div className="flex h-11 shrink-0 items-center gap-2 border-b px-2 sm:px-3">
        <div className="flex min-w-0 flex-1 items-center">{toolbar}</div>
        <DeleteAgentButton agent={agent} placement="toolbar" />
        <Button
          variant="ghost"
          size="sm"
          className="text-muted-foreground"
          disabled={replying || (messages.length === 0 && olderCursor === null)}
          title={replying ? "Wait for the reply to finish" : "Clear this conversation and start over"}
          onClick={() => {
            setClearError(undefined);
            setConfirmingNewChat(true);
          }}
        >
          <SquarePen />
          New chat
        </Button>
      </div>
      <AlertDialog open={confirmingNewChat} onOpenChange={(open) => !clearing && setConfirmingNewChat(open)}>
        <AlertDialogContent>
          <AlertDialogHeader>
            <AlertDialogTitle>Start a new chat?</AlertDialogTitle>
            <AlertDialogDescription>
              {`All messages with ${agent.name} will be deleted and it won't remember this conversation. Widgets, schedules and background tasks are kept.`}
            </AlertDialogDescription>
          </AlertDialogHeader>
          {clearError && <p className="text-sm text-destructive">{clearError}</p>}
          <AlertDialogFooter>
            <AlertDialogCancel disabled={clearing}>Cancel</AlertDialogCancel>
            <AlertDialogAction variant="destructive" disabled={clearing} onClick={() => void startNewChat()}>
              {clearing && <LoaderCircle aria-hidden className="animate-spin" />}
              {clearing ? "Clearing…" : "Clear and start new"}
            </AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
      <WidgetStrip widgets={widgets} actions={{ setSize, remove, refresh, edit: editWidget }} />
      <MessageScroller className="flex-1 min-h-0">
        <MessageScrollerViewport
          aria-label={`Conversation with ${agent.name}`}
          onScroll={(event) => {
            if (event.currentTarget.scrollTop < LOAD_OLDER_WITHIN_PX && !olderFailed) void loadOlder();
          }}
        >
          {/* Outside the content on purpose: the scroller spots a prepend by its first item moving down, and this must not be that item. */}
          {olderCursor !== null && (
            <div className="flex justify-center pt-4">
              <Button variant="ghost" size="sm" disabled={loadingOlder} onClick={() => void loadOlder()}>
                {loadingOlder && <LoaderCircle aria-hidden className="animate-spin" />}
                {loadingOlder ? "Loading…" : olderFailed ? "Couldn't load. Try again" : "Load more"}
              </Button>
            </div>
          )}
          <MessageScrollerContent className="mx-auto w-full max-w-3xl px-4 py-6 sm:px-6">
            {messages.length === 0 && (
              <MessageScrollerItem>
                <p className="text-center text-xs text-muted-foreground">Ask {agent.name} anything to get started.</p>
              </MessageScrollerItem>
            )}
            {messages.map((message, index) => (
              <MessageScrollerItem key={message.id} messageId={message.id}>
                <ChatBubble
                  message={message}
                  agent={agent}
                  working={waiting && index === messages.length - 1}
                  onLogin={setLogin}
                  onContinue={continueChat}
                  widgets={widgets}
                  onWidgetAdded={(widget, text, cards) => {
                    addWidget(widget);
                    // The server saved this to the conversation too, so this only shows it without a reload.
                    setMessages((prev) => [...prev, { id: newId(), role: "agent", content: text, cards }]);
                  }}
                  onScheduled={(text) => setMessages((prev) => [...prev, { id: newId(), role: "agent", content: text }])}
                />
              </MessageScrollerItem>
            ))}
            {/* Once a reply has started, ChatBubble shows the dots inside it, under one avatar. */}
            {waiting && messages.at(-1)?.role !== "agent" && (
              <MessageScrollerItem>
                <TypingIndicator agent={agent} />
              </MessageScrollerItem>
            )}
            {pendingTasks.map((task) => (
              <MessageScrollerItem key={task.id}>
                <p className="flex min-w-0 items-center gap-2 text-xs text-muted-foreground">
                  <LoaderCircle aria-hidden className="size-3.5 shrink-0 animate-spin text-primary" />
                  <span className="truncate">Working in the background: {task.title}. You can leave this page.</span>
                </p>
              </MessageScrollerItem>
            ))}
          </MessageScrollerContent>
        </MessageScrollerViewport>
        <MessageScrollerButton />
      </MessageScroller>

      <Composer
        agentName={agent.name}
        modelName={modelName}
        busy={replying}
        useBrowser={useBrowser}
        onUseBrowserChange={setUseBrowser}
        onSend={send}
      />

      <BrowserLoginDialog
        agentId={agent.id}
        open={!!login}
        initialUrl={login?.url}
        reason={login?.reason}
        onOpenChange={(open) => !open && setLogin(undefined)}
        onSignedIn={() => void send("I've signed in. Please continue.", [])}
      />
    </div>
  );
}

/** Makes the URLs in a reply clickable. Only http(s) links are created, so model output can't produce a script link. */
function LinkedText({ text }: { text: string }) {
  return text.split(/(https?:\/\/[^\s<>"'`)\]]+)/g).map((part, index) => {
    // Odd indexes are the regex's captured URLs.
    if (index % 2 === 0) return part;
    const url = part.replace(/[.,;:!?]+$/, "");
    return (
      <span key={index}>
        <a href={url} target="_blank" rel="noopener noreferrer nofollow" className="break-all text-primary underline">
          {url}
        </a>
        {part.slice(url.length)}
      </span>
    );
  });
}

function ChatBubble({
  message,
  agent,
  working,
  onLogin,
  onContinue,
  widgets,
  onWidgetAdded,
  onScheduled,
}: {
  message: ChatMessage;
  agent: AgentIdentity;
  working?: boolean;
  onLogin: (request: LoginRequest) => void;
  onContinue: (content: string, display?: string) => void;
  widgets: WidgetRecord[];
  onWidgetAdded: (widget: WidgetRecord, message: string, cards: ChatCard[]) => void;
  onScheduled: (message: string) => void;
}) {
  if (message.role === "user") {
    return (
      <Message align="end">
        <MessageContent>
          {message.attachments && message.attachments.length > 0 && (
            <div className="flex flex-wrap justify-end gap-1.5">
              {message.attachments.map((name) => (
                <FileChip key={name} name={name} />
              ))}
            </div>
          )}
          {message.content && (
            <Bubble>
              <BubbleContent className="rounded-2xl px-3.5 py-2.5 whitespace-pre-wrap">{message.display ?? message.content}</BubbleContent>
            </Bubble>
          )}
        </MessageContent>
      </Message>
    );
  }

  return (
    <Message className="gap-3">
      <AgentMessageAvatar agent={agent} />
      <MessageContent>
        {message.steps && message.steps.length > 0 && (
          <ul className="flex flex-col gap-1">
            {message.steps.map((step, index) => (
              <li key={index} className="flex min-w-0 items-center gap-1.5 text-xs text-muted-foreground">
                <Wrench aria-hidden className="size-3 shrink-0" />
                <span className="truncate">{step}</span>
              </li>
            ))}
          </ul>
        )}
        {message.content && (
          <Bubble variant="ghost">
            <BubbleContent
              role={message.failed ? "alert" : undefined}
              className={cn("whitespace-pre-wrap", message.failed && "text-destructive")}
            >
              {message.failed ? message.content : <LinkedText text={message.content} />}
            </BubbleContent>
          </Bubble>
        )}
        {!message.past && message.logins?.map((request) => (
          <Button key={request.url} variant="outline" size="sm" className="self-start" onClick={() => onLogin(request)}>
            <LogIn />
            Sign in to {hostOf(request.url)}
          </Button>
        ))}
        {message.cards?.map((card, index) => {
          if (card.kind === "connect") {
            if (message.past) return <PastConnectCard key={index} slug={card.app} reason={card.reason} />;
            return (
              <AppConnectCard
                key={index}
                slug={card.app}
                reason={card.reason}
                reconnect={card.reconnect}
                onConnected={(appName) => onContinue(`I've connected ${appName}. Verify the connection, then continue with what's left of my request without repeating anything you've already done.`)}
              />
            );
          }
          if (card.kind === "approval") {
            return (
              <AppApprovalCard
                key={`${card.approval.id}:${card.outcome?.status ?? "open"}`}
                agentId={agent.id}
                approval={card.approval}
                outcome={card.outcome}
                onFinished={(display, forAgent) => onContinue(forAgent, display)}
              />
            );
          }
          if (card.kind === "widget_offer") {
            return (
              <WidgetOfferCard
                key={index}
                title={card.title}
                reason={card.reason}
                past={message.past}
                onAnswer={(yes) =>
                  yes
                    ? onContinue(`Yes, create a widget for ${card.title}. Use what you already have, and only fetch what's missing.`, "Yes, create a widget")
                    : onContinue(`No, I don't want a widget for ${card.title}. Acknowledge in a few words, and don't offer it again.`, "No thanks")
                }
              />
            );
          }
          if (card.kind === "widget_designs") {
            return (
              <WidgetDesignsCard
                key={`${card.proposal.id}:${card.outcome?.status ?? "open"}`}
                proposal={card.proposal}
                outcome={card.outcome}
                onAdded={onWidgetAdded}
                onRetry={() =>
                  onContinue(
                    card.proposal.edit
                      ? `That change to my widget ${card.proposal.title} isn't right. Show me up to four other options, each in a different style, with the same data.`
                      : `None of those designs for ${card.proposal.title} is right. Show me up to four different ones, each in a different style, using the same data.`,
                    "Show other designs",
                  )
                }
              />
            );
          }
          if (card.kind === "schedule") {
            return <ScheduleCard key={`${card.proposal.id}:${card.outcome?.status ?? "open"}`} proposal={card.proposal} outcome={card.outcome} past={message.past} widgets={widgets} onScheduled={onScheduled} />;
          }
          if (card.kind === "result") return <ResultCardView key={index} card={card.card} />;
          return <UnreadableCardNote key={index} />;
        })}
        {working && <TypingDots agentName={agent.name} />}
      </MessageContent>
    </Message>
  );
}

function AgentMessageAvatar({ agent }: { agent: AgentIdentity }) {
  return (
    <MessageAvatar className="self-start bg-transparent">
      <AgentAvatar avatar={agent.avatar} color={agent.color} className="size-8 rounded-lg" />
    </MessageAvatar>
  );
}

function TypingIndicator({ agent }: { agent: AgentIdentity }) {
  return (
    <Message className="gap-3">
      <AgentMessageAvatar agent={agent} />
      <TypingDots agentName={agent.name} />
    </Message>
  );
}

function TypingDots({ agentName }: { agentName: string }) {
  return (
    <div className="flex h-8 items-center gap-1">
      <span className="sr-only">{agentName} is working</span>
      {["", "[animation-delay:150ms]", "[animation-delay:300ms]"].map((delay) => (
        <span
          key={delay}
          aria-hidden
          className={cn("size-1.5 animate-bounce rounded-full bg-muted-foreground/60", delay)}
        />
      ))}
    </div>
  );
}

function FileChip({ name, onRemove }: { name: string; onRemove?: () => void }) {
  return (
    <span className="inline-flex h-7 max-w-52 items-center gap-1.5 rounded-lg bg-muted pr-1 pl-2 text-xs font-medium">
      <FileText className="size-3.5 shrink-0 text-muted-foreground" />
      <span className="truncate pr-1">{name}</span>
      {onRemove && (
        <button
          type="button"
          aria-label={`Remove ${name}`}
          onClick={onRemove}
          className="flex size-5 shrink-0 items-center justify-center rounded text-muted-foreground hover:bg-background hover:text-foreground"
        >
          <X className="size-3" />
        </button>
      )}
    </span>
  );
}

type PendingFile = { id: string; name: string; data: string; bytes: number };

function readFileData(file: File): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => {
      const result = String(reader.result ?? "");
      const comma = result.indexOf(",");
      resolve(comma === -1 ? result : result.slice(comma + 1));
    };
    reader.onerror = () => reject(new Error("That file couldn't be read."));
    reader.readAsDataURL(file);
  });
}

function Composer({
  agentName,
  modelName,
  busy,
  useBrowser,
  onUseBrowserChange,
  onSend,
}: {
  agentName: string;
  modelName: string;
  busy: boolean;
  useBrowser: boolean;
  onUseBrowserChange: (on: boolean) => void;
  onSend: (content: string, files: { name: string; data: string }[], display?: string) => void;
}) {
  const [prompt, setPrompt] = useState("");
  const [files, setFiles] = useState<PendingFile[]>([]);
  const [fileError, setFileError] = useState<string | null>(null);
  const [readingFiles, setReadingFiles] = useState(false);
  const [schedule, setSchedule] = useState(SCHEDULE_OPTIONS[0].value);
  const fileInput = useRef<HTMLInputElement>(null);

  const scheduleLabel = SCHEDULE_OPTIONS.find((option) => option.value === schedule)?.label;
  const canSend = !busy && !readingFiles && (prompt.trim().length > 0 || files.length > 0);

  function submit(event?: FormEvent) {
    event?.preventDefault();
    if (!canSend) return;
    const text = prompt.trim();
    const payload = files.map(({ name, data }) => ({ name, data }));
    const repeat = SCHEDULE_OPTIONS.find((option) => option.value === schedule)?.note;
    if (repeat && text) {
      // The agent turns this into a schedule card, which the user confirms. The chat only shows what they typed.
      onSend(`${text}\n\n[I chose to repeat this ${repeat} with the schedule menu. Call propose_schedule so I can check the details.]`, payload, text);
    } else {
      onSend(text, payload);
    }
    setPrompt("");
    setFiles([]);
    setFileError(null);
    setSchedule(SCHEDULE_OPTIONS[0].value);
  }

  async function addFiles(picked: File[]) {
    setReadingFiles(true);
    const next = [...files];
    let error: string | null = null;
    try {
      for (const file of picked) {
        const problem = chatFileProblem(
          file.name,
          file.size,
          next.length,
          next.reduce((sum, item) => sum + item.bytes, 0),
        );
        if (problem) {
          error = problem;
          continue;
        }
        try {
          const data = await readFileData(file);
          next.push({ id: crypto.randomUUID(), name: file.name, data, bytes: file.size });
        } catch {
          error = `${file.name} couldn't be read.`;
        }
      }
      setFiles(next);
      setFileError(error);
    } finally {
      setReadingFiles(false);
    }
  }

  function handleKeyDown(event: KeyboardEvent<HTMLTextAreaElement>) {
    if (event.key === "Enter" && !event.shiftKey && !event.nativeEvent.isComposing) {
      event.preventDefault();
      submit();
    }
  }

  return (
    <form onSubmit={submit} className="mx-auto w-full max-w-3xl shrink-0 px-4 pb-4 sm:px-6">
      {/* InputGroup dims itself when any child is disabled; only the send button ever is, so opt out. */}
      <InputGroup className="rounded-2xl bg-card shadow-sm has-disabled:bg-card has-disabled:opacity-100 dark:bg-card dark:has-disabled:bg-card">
        {files.length > 0 && (
          <InputGroupAddon align="block-start" className="flex-wrap gap-1.5 px-3 pt-3">
            {files.map((file) => (
              <FileChip
                key={file.id}
                name={file.name}
                onRemove={() => {
                  setFiles((current) => current.filter((item) => item.id !== file.id));
                  setFileError(null);
                }}
              />
            ))}
          </InputGroupAddon>
        )}

        <InputGroupTextarea
          value={prompt}
          onChange={(event) => setPrompt(event.target.value)}
          onKeyDown={handleKeyDown}
          placeholder={`Message ${agentName}…`}
          aria-label={`Message ${agentName}`}
          className="max-h-40 min-h-13 px-4 pt-3.5"
        />

        <InputGroupAddon align="block-end" className="gap-1 px-2.5 pb-2.5">
          <input
            ref={fileInput}
            type="file"
            accept={CHAT_FILE_ACCEPT}
            multiple
            hidden
            onChange={(event) => {
              const picked = Array.from(event.target.files ?? []);
              event.target.value = "";
              if (picked.length > 0) void addFiles(picked);
            }}
          />
          <InputGroupButton
            size="icon-sm"
            aria-label="Attach a PDF or text file"
            title="Attach a PDF or text file"
            className="rounded-full"
            onClick={() => fileInput.current?.click()}
          >
            <Paperclip />
          </InputGroupButton>

          <InputGroupButton
            size="sm"
            aria-pressed={useBrowser}
            title="Let the agent use the cloud browser"
            onClick={() => onUseBrowserChange(!useBrowser)}
            className={cn(
              "h-8 rounded-full px-2.5",
              useBrowser && "bg-primary/10 text-primary hover:bg-primary/15 hover:text-primary",
            )}
          >
            <Globe />
            <span className="max-sm:sr-only">Browser</span>
          </InputGroupButton>

          <DropdownMenu>
            <DropdownMenuTrigger
              render={<InputGroupButton size="sm" className="h-8 rounded-full px-2.5" aria-label="Schedule" />}
            >
              <CalendarClock />
              <span className="max-sm:sr-only">{scheduleLabel}</span>
              <ChevronDown className="size-3.5! opacity-60" />
            </DropdownMenuTrigger>
            <DropdownMenuContent side="top" align="start" className="w-40">
              <DropdownMenuRadioGroup value={schedule} onValueChange={setSchedule}>
                {SCHEDULE_OPTIONS.map((option) => (
                  <DropdownMenuRadioItem key={option.value} value={option.value} closeOnClick>
                    {option.label}
                  </DropdownMenuRadioItem>
                ))}
              </DropdownMenuRadioGroup>
            </DropdownMenuContent>
          </DropdownMenu>

          <InputGroupText className="ml-auto pr-1.5 text-xs whitespace-nowrap max-xl:hidden">{modelName}</InputGroupText>
          <InputGroupButton
            type="submit"
            size="icon-sm"
            variant="default"
            aria-label="Send message"
            disabled={!canSend}
            className="rounded-full max-xl:ml-auto"
          >
            <ArrowUp />
          </InputGroupButton>
        </InputGroupAddon>
      </InputGroup>
      {fileError && (
        <p role="alert" className="px-1 pt-2 text-xs text-destructive">
          {fileError}
        </p>
      )}
    </form>
  );
}
