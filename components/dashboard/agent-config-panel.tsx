import { AgentIdentityEditor, AgentInstructionsEditor } from "@/components/dashboard/agent-config-editors";
import { DeleteAgentButton } from "@/components/dashboard/delete-agent-button";
import { AgentPanelSection } from "@/components/dashboard/agent-panel-section";
import { BackgroundTasks } from "@/components/dashboard/background-tasks";
import { CloudBrowserPreview } from "@/components/dashboard/cloud-browser-preview";
import { SchedulingPanel } from "@/components/schedules/scheduling-panel";
import { Separator } from "@/components/ui/separator";

/** Right-hand panel of the agent page: identity, instructions, cloud browser, background tasks and scheduling. */
export function AgentConfigPanel({
  agent,
  modelName,
}: {
  agent: { id: string; name: string; avatar: string; color: string; instructions: string | null };
  modelName: string;
}) {
  return (
    <div className="flex flex-col gap-5 p-5">
      <AgentIdentityEditor agent={agent} modelName={modelName} />
      <Separator />
      <AgentInstructionsEditor agentId={agent.id} instructions={agent.instructions ?? ""} />
      <Separator />
      <AgentPanelSection title="Cloud Browser">
        <CloudBrowserPreview agentId={agent.id} agentName={agent.name} />
      </AgentPanelSection>
      <Separator />
      <AgentPanelSection title="Background Tasks">
        <BackgroundTasks agentId={agent.id} />
      </AgentPanelSection>
      <Separator />
      <AgentPanelSection title="Scheduling">
        <SchedulingPanel agentId={agent.id} />
      </AgentPanelSection>
      <Separator />
      <DeleteAgentButton agent={{ id: agent.id, name: agent.name }} placement="panel" />
    </div>
  );
}
