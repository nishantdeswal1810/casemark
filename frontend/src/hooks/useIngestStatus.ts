"use client";
import { useEffect, useState } from "react";
import { api, type DocumentOut } from "@/lib/api";

export interface StageEvent {
  doc_id: string;
  stage: string;
  status: "start" | "end" | "error";
  detail?: Record<string, unknown>;
}

export function useIngestStatus(docId: string, initial?: DocumentOut) {
  const [doc, setDoc] = useState<DocumentOut | undefined>(initial);
  const [events, setEvents] = useState<StageEvent[]>([]);

  useEffect(() => {
    if (!docId) return;
    let alive = true;
    api.getDocument(docId).then((d) => alive && setDoc(d)).catch(() => {});
    const src = new EventSource(api.documentStatusUrl(docId));
    src.addEventListener("stage", (e: MessageEvent) => {
      try {
        const payload = JSON.parse(e.data);
        setEvents((p) => [...p, payload]);
        if (payload.stage === "done" || payload.stage === "failed") {
          api.getDocument(docId).then((d) => alive && setDoc(d)).catch(() => {});
        }
      } catch {}
    });
    src.onerror = () => src.close();
    return () => {
      alive = false;
      src.close();
    };
  }, [docId]);

  return { doc, events };
}
