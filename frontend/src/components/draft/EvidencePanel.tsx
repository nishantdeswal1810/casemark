"use client";
import { useEffect, useRef } from "react";
import { Card } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { cn } from "@/lib/utils";
import type { MemoSection } from "@/lib/api";

interface Props {
  sections: MemoSection[];
  selectedChunkId: string | null;
}

export default function EvidencePanel({ sections, selectedChunkId }: Props) {
  // Build a flat de-duped citation list across sections
  const seen = new Set<string>();
  const items = sections.flatMap((s) =>
    s.citations
      .filter((c) => {
        if (seen.has(c.chunk_id)) return false;
        seen.add(c.chunk_id);
        return true;
      })
      .map((c) => ({ ...c, section: s.name }))
  );

  const refs = useRef<Record<string, HTMLDivElement | null>>({});

  useEffect(() => {
    if (selectedChunkId && refs.current[selectedChunkId]) {
      refs.current[selectedChunkId]?.scrollIntoView({ behavior: "smooth", block: "center" });
    }
  }, [selectedChunkId]);

  return (
    <div className="space-y-2">
      <div className="sticky top-0 z-10 bg-background/80 px-1 py-2 backdrop-blur">
        <h3 className="text-sm font-medium">Evidence ({items.length})</h3>
        <p className="text-xs text-muted-foreground">Click a citation in the draft to highlight its source.</p>
      </div>
      <div className="space-y-2">
        {items.map((c) => (
          <Card
            key={c.chunk_id}
            ref={(el) => (refs.current[c.chunk_id] = el)}
            className={cn("evidence-card p-3 text-sm", selectedChunkId === c.chunk_id && "highlight")}
          >
            <div className="flex items-center gap-2 text-[11px] text-muted-foreground">
              <Badge variant="outline">{c.section}</Badge>
              <span>p{c.page_no}</span>
              {c.low_conf && <Badge variant="warn">low-conf</Badge>}
              <span className="ml-auto font-mono text-[10px]">{c.chunk_id.slice(0, 8)}</span>
            </div>
            <p className="mt-1.5 whitespace-pre-wrap text-foreground/90">{c.snippet || "(no snippet)"}</p>
          </Card>
        ))}
        {items.length === 0 && <p className="text-sm text-muted-foreground">No citations on this draft yet.</p>}
      </div>
    </div>
  );
}
