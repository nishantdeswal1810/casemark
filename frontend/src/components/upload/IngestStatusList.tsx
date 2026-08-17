"use client";
import Link from "next/link";
import { CheckCircle2, AlertCircle, Loader2 } from "lucide-react";
import { useIngestStatus, type StageEvent } from "@/hooks/useIngestStatus";
import { Badge } from "@/components/ui/badge";
import type { DocumentOut } from "@/lib/api";

const STAGES = ["extracting", "extracting_fields", "chunking", "indexing", "done"] as const;

function StageDot({ ok, current, label }: { ok: boolean; current: boolean; label: string }) {
  return (
    <div className="flex items-center gap-1 text-xs">
      {ok ? (
        <CheckCircle2 className="h-3.5 w-3.5 text-emerald-500" />
      ) : current ? (
        <Loader2 className="h-3.5 w-3.5 animate-spin text-primary" />
      ) : (
        <span className="h-3.5 w-3.5 rounded-full border border-muted-foreground/30" />
      )}
      <span className={ok ? "text-foreground" : "text-muted-foreground"}>{label}</span>
    </div>
  );
}

function StatusRow({ doc }: { doc: DocumentOut }) {
  const { doc: live, events } = useIngestStatus(doc.id, doc);
  const reached = new Set<string>();
  let active: string | null = null;
  for (const e of events) {
    if (e.status === "start") active = e.stage;
    if (e.status === "end") {
      reached.add(e.stage);
      active = null;
    }
  }
  if (live?.status === "done") {
    STAGES.forEach((s) => reached.add(s));
    active = null;
  }
  const failed = live?.status === "failed";
  return (
    <div className="rounded-md border bg-card p-4">
      <div className="flex items-center justify-between">
        <div className="font-medium">
          <Link href={`/docs/${doc.id}`} className="hover:underline">
            {live?.filename || doc.filename}
          </Link>
        </div>
        <div className="flex items-center gap-2 text-xs text-muted-foreground">
          {live?.doc_type && <Badge variant="outline">{live.doc_type}</Badge>}
          {(live?.low_conf_pages ?? 0) > 0 && (
            <Badge variant="warn">{live?.low_conf_pages} low-conf</Badge>
          )}
          {failed && <Badge variant="danger">failed</Badge>}
        </div>
      </div>
      <div className="mt-3 flex flex-wrap gap-3">
        {STAGES.map((s) => (
          <StageDot key={s} ok={reached.has(s)} current={active === s} label={s.replace("_", " ")} />
        ))}
      </div>
      {failed && live?.error && <p className="mt-2 text-xs text-destructive">{live.error}</p>}
      {events.length > 0 && (
        <details className="mt-2 text-xs text-muted-foreground">
          <summary className="cursor-pointer">events</summary>
          <ul className="mt-1 space-y-0.5">
            {events.slice(-8).map((e: StageEvent, i) => (
              <li key={i} className="font-mono">
                {e.stage} {e.status} {e.detail ? JSON.stringify(e.detail) : ""}
              </li>
            ))}
          </ul>
        </details>
      )}
    </div>
  );
}

export default function IngestStatusList({ docs }: { docs: DocumentOut[] }) {
  if (!docs.length) return null;
  return (
    <div className="space-y-3">
      <h3 className="text-sm font-medium text-muted-foreground">Ingesting</h3>
      {docs.map((d) => (
        <StatusRow key={d.id} doc={d} />
      ))}
    </div>
  );
}
