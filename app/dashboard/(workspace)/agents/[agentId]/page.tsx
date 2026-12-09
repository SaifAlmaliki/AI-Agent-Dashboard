import type { Metadata } from "next";
import { notFound } from "next/navigation";
import { AgentChat } from "@/components/dashboard/agent-chat";
import { AgentConfigPanel } from "@/components/dashboard/agent-config-panel";
import { AgentDetailsSheet } from "@/components/dashboard/agent-details-sheet";
import { ServiceUnavailable } from "@/components/service-unavailable";
import { BUILTIN_MODEL_LABEL } from "@/lib/agent-runtime/model";
import { getUserAgent } from "@/lib/api/agents";
import { tryApi } from "@/lib/api/client";
import { getMessagePage } from "@/lib/api/conversation";
import { listWidgets } from "@/lib/api/widgets";
import { requireApiAuth } from "@/lib/session";

type Props = { params: Promise<{ agentId: string }> };

export async function generateMetadata({ params }: Props): Promise<Metadata> {
  const [{ agentId }, auth] = await Promise.all([params, requireApiAuth()]);
  const loaded = await tryApi(() => getUserAgent(auth, agentId));
  if (!loaded.ok) return { title: "Agent" };
  return { title: loaded.value?.name ?? "Agent not found" };
}

export default async function AgentPage({ params }: Props) {
  const [{ agentId }, auth] = await Promise.all([params, requireApiAuth()]);
  const loaded = await tryApi(() => getUserAgent(auth, agentId));
  if (!loaded.ok) return <ServiceUnavailable message={loaded.message} />;
  const agent = loaded.value;
  if (!agent) notFound();

  const [history, widgets] = await Promise.all([tryApi(() => getMessagePage(auth, agent.id)), tryApi(() => listWidgets(auth, { agentId: agent.id }))]);
  if (!history.ok) return <ServiceUnavailable message={history.message} />;
  if (!widgets.ok) return <ServiceUnavailable message={widgets.message} />;
  const identity = { name: agent.name, avatar: agent.avatar, color: agent.color };
  const modelName = BUILTIN_MODEL_LABEL;
  const panel = (
    <AgentConfigPanel
      agent={{
        ...identity,
        id: agent.id,
        instructions: agent.instructions,
      }}
      modelName={modelName}
    />
  );

  return (
    // Fills the viewport under the 3.5rem header, so the chat and the panel scroll independently.
    <div className="flex h-[calc(100svh-3.5rem)] min-w-0">
      <div className="flex min-w-0 flex-1 flex-col">
        <AgentChat
          key={agent.id}
          agent={{ ...identity, id: agent.id }}
          modelName={modelName}
          history={history.value}
          widgets={widgets.value}
          toolbar={
            <div className="lg:hidden">
              <AgentDetailsSheet>{panel}</AgentDetailsSheet>
            </div>
          }
        />
      </div>
      <aside
        aria-label="Agent details"
        className="hidden w-[340px] shrink-0 overflow-y-auto border-l bg-card/40 lg:block xl:w-[380px]"
      >
        {panel}
      </aside>
    </div>
  );
}
