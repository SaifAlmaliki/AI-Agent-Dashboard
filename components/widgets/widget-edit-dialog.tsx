"use client";

import { useState } from "react";
import { Sparkles } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Textarea } from "@/components/ui/textarea";

const IDEAS = ["Make it more colorful", "Show me other styles", "Add an illustration", "Add a trend chart", "Update it less often"];
const MAX_REQUEST = 800;

/** Asks what should change. The agent shows the result on a card in its chat, and nothing changes until the user applies it. */
export function WidgetEditDialog({ title, open, onOpenChange, onSubmit }: { title: string; open: boolean; onOpenChange: (open: boolean) => void; onSubmit: (request: string) => void }) {
  const [request, setRequest] = useState("");
  const text = request.trim();

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent>
        <form
          className="contents"
          onSubmit={(event) => {
            event.preventDefault();
            if (!text) return;
            onSubmit(text);
            setRequest("");
            onOpenChange(false);
          }}
        >
          <DialogHeader>
            <DialogTitle>Edit {title} with AI</DialogTitle>
            <DialogDescription>Say what you&apos;d like to change. The agent will show you the result in its chat, and nothing changes until you apply it.</DialogDescription>
          </DialogHeader>
          <Textarea autoFocus aria-label="What should change" placeholder="Make it green and show the weekly trend" maxLength={MAX_REQUEST} rows={3} value={request} onChange={(event) => setRequest(event.target.value)} />
          <div className="flex flex-wrap gap-1.5">
            {IDEAS.map((idea) => (
              <Button key={idea} type="button" size="xs" variant="outline" onClick={() => setRequest(idea)}>
                {idea}
              </Button>
            ))}
          </div>
          <DialogFooter>
            <Button type="submit" disabled={!text}>
              <Sparkles />
              Ask the agent
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}
