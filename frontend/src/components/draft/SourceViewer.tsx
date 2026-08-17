"use client";
import { useEffect, useMemo, useRef, useState } from "react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { api, type DocumentDetail } from "@/lib/api";
import { cn } from "@/lib/utils";

interface Props {
  docIds: string[];
  activeDocId: string | null;
  activePageNo: number | null;
  onPickDoc: (docId: string) => void;
  highlightChunkId?: string | null;
}

type ViewMode = "original" | "extracted";

const METHOD_LABEL: Record<string, string> = {
  pdf_text: "PDF text layer",
  tesseract: "Tesseract OCR",
  gemini_vision: "Gemini Vision",
  docx: "DOCX",
  image: "Image",
  text: "Plain text",
};

function cleanText(raw: string): string {
  if (!raw) return "";
  // Strip lines that are only bullet markers / orphan punctuation so the extracted view
  // doesn't show a wall of "•" rows when the LLM transcribed a list with empty items.
  const lines = raw
    .replace(/\r\n?/g, "\n")
    .split("\n")
    .map((l) => l.replace(/[\t ]+$/g, ""));
  const cleaned: string[] = [];
  for (const l of lines) {
    const stripped = l.replace(/^[\s•·▪►‣⁃‒–—\-\*]+$/g, "");
    if (stripped.trim() === "" && cleaned[cleaned.length - 1]?.trim() === "") continue; // collapse multi-blank
    cleaned.push(stripped);
  }
  return cleaned.join("\n").trim();
}

export default function SourceViewer({
  docIds,
  activeDocId,
  activePageNo,
  onPickDoc,
  highlightChunkId,
}: Props) {
  const [docs, setDocs] = useState<Record<string, DocumentDetail>>({});
  const [view, setView] = useState<ViewMode>("original");
  const pageRefs = useRef<Record<string, HTMLDivElement | null>>({});

  useEffect(() => {
    if (!docIds.length) return;
    let alive = true;
    Promise.all(docIds.map((id) => api.getDocument(id).catch(() => null))).then((arr) => {
      if (!alive) return;
      const map: Record<string, DocumentDetail> = {};
      for (const d of arr) if (d) map[d.id] = d;
      setDocs(map);
    });
    return () => {
      alive = false;
    };
  }, [docIds]);

  const active = activeDocId && docs[activeDocId] ? docs[activeDocId] : null;

  // When in "extracted" view and a page is selected, scroll the matching page block into view.
  useEffect(() => {
    if (view !== "extracted" || !active || !activePageNo) return;
    const key = `${active.id}#${activePageNo}`;
    const el = pageRefs.current[key];
    if (el) el.scrollIntoView({ behavior: "smooth", block: "start" });
  }, [view, active, activePageNo]);

  const fields = useMemo(() => {
    if (!active) return {} as Record<string, any>;
    return Object.fromEntries(active.fields.map((f) => [f.field_name, f.value]));
  }, [active]);

  return (
    <div className="space-y-2">
      <div className="sticky top-0 z-10 -mt-1 bg-background/90 px-1 pt-2 pb-2 backdrop-blur">
        <div className="flex items-center justify-between">
          <h3 className="text-sm font-medium">Source documents</h3>
          <div className="inline-flex rounded-md border bg-card p-0.5 text-xs">
            <button
              className={cn(
                "rounded px-2 py-0.5",
                view === "original" ? "bg-primary text-primary-foreground" : "hover:bg-accent"
              )}
              onClick={() => setView("original")}
            >
              Original
            </button>
            <button
              className={cn(
                "rounded px-2 py-0.5",
                view === "extracted" ? "bg-primary text-primary-foreground" : "hover:bg-accent"
              )}
              onClick={() => setView("extracted")}
            >
              Extracted
            </button>
          </div>
        </div>
        <p className="mt-1 text-xs text-muted-foreground">
          Click a citation in the draft to jump here. <b>Extracted</b> shows the OCR/text the agent saw.
        </p>
        <div className="mt-2 flex flex-wrap gap-1">
          {docIds.map((id) => {
            const d = docs[id];
            return (
              <button
                key={id}
                onClick={() => onPickDoc(id)}
                className={cn(
                  "rounded-md border px-2 py-1 text-xs hover:bg-accent",
                  id === activeDocId && "bg-primary text-primary-foreground border-primary"
                )}
                title={d?.filename || id}
              >
                {d?.filename ? d.filename.slice(0, 24) : id.slice(0, 6)}
              </button>
            );
          })}
        </div>
      </div>

      {!active && <p className="text-sm text-muted-foreground">Pick a source above, or click a citation in the draft.</p>}

      {active && (
        <div className="space-y-2">
          <div className="flex flex-wrap items-center gap-2 text-xs">
            <Badge variant="outline">{active.doc_type || "doc"}</Badge>
            <Badge variant="outline">
              {active.page_count} page{active.page_count === 1 ? "" : "s"}
            </Badge>
            {activePageNo ? <Badge variant="good">jumped to p{activePageNo}</Badge> : null}
            {active.low_conf_pages > 0 && <Badge variant="warn">{active.low_conf_pages} low-conf</Badge>}
            <a
              href={api.rawDocumentUrl(active.id)}
              target="_blank"
              rel="noreferrer"
              className="ml-auto text-muted-foreground underline"
            >
              open original
            </a>
          </div>

          {view === "original" ? (
            <OriginalView doc={active} pageNo={activePageNo} />
          ) : (
            <ExtractedView
              doc={active}
              highlightPage={activePageNo}
              highlightChunkId={highlightChunkId}
              fields={fields}
              pageRefs={pageRefs}
            />
          )}
        </div>
      )}
    </div>
  );
}

function OriginalView({ doc, pageNo }: { doc: DocumentDetail; pageNo: number | null }) {
  if (doc.mime === "application/pdf") {
    return (
      <iframe
        key={`${doc.id}#${pageNo || 1}`}
        src={`${api.rawDocumentUrl(doc.id)}#page=${pageNo || 1}&view=FitH`}
        className="h-[640px] w-full rounded border bg-white"
        title={doc.filename}
      />
    );
  }
  if (doc.mime?.startsWith("image/")) {
    return (
      // eslint-disable-next-line @next/next/no-img-element
      <img
        src={api.rawDocumentUrl(doc.id)}
        alt={doc.filename}
        className="max-h-[640px] w-full rounded border bg-white object-contain"
      />
    );
  }
  return (
    <div className="rounded border p-4 text-sm">
      <p className="mb-2 text-muted-foreground">Preview not available in-browser for {doc.mime}.</p>
      <a className="underline" href={api.rawDocumentUrl(doc.id)} target="_blank" rel="noreferrer">
        Download {doc.filename}
      </a>
    </div>
  );
}

function ExtractedView({
  doc,
  highlightPage,
  fields,
  pageRefs,
}: {
  doc: DocumentDetail;
  highlightPage: number | null;
  highlightChunkId?: string | null;
  fields: Record<string, any>;
  pageRefs: React.MutableRefObject<Record<string, HTMLDivElement | null>>;
}) {
  const summary = fields.summary as string | undefined;
  const parties = (fields.parties as any[]) || [];
  const dates = (fields.dates as any[]) || [];
  const monetary = (fields.monetary_amounts as any[]) || [];

  return (
    <div className="space-y-3">
      {(summary || parties.length || dates.length || monetary.length) ? (
        <div className="rounded-md border bg-muted/30 p-3 text-xs">
          {summary && <p className="mb-2 text-foreground/90">{summary}</p>}
          <div className="flex flex-wrap gap-2">
            {parties.slice(0, 6).map((p: any, i: number) => (
              <Badge key={i} variant="outline">
                {p.name}
                {p.role ? ` (${p.role})` : ""}
              </Badge>
            ))}
            {dates.slice(0, 6).map((d: any, i: number) => (
              <Badge key={i} variant="outline">
                {d.iso_date || d.raw}
              </Badge>
            ))}
            {monetary.slice(0, 6).map((m: any, i: number) => (
              <Badge key={i} variant="outline">
                {m.raw}
              </Badge>
            ))}
          </div>
        </div>
      ) : null}

      <div className="max-h-[640px] space-y-3 overflow-y-auto rounded border bg-white p-3">
        {doc.pages.map((p) => {
          const key = `${doc.id}#${p.page_no}`;
          const highlight = highlightPage === p.page_no;
          return (
            <div
              key={p.page_no}
              ref={(el) => (pageRefs.current[key] = el)}
              className={cn(
                "rounded border p-3 transition-colors",
                p.low_confidence && "border-amber-400 bg-amber-50/30",
                highlight && "ring-2 ring-primary"
              )}
            >
              <div className="mb-2 flex flex-wrap items-center gap-2 text-[11px]">
                <Badge variant="outline">Page {p.page_no}</Badge>
                <Badge variant={p.source_method === "gemini_vision" ? "warn" : "secondary"}>
                  {METHOD_LABEL[p.source_method] || p.source_method}
                </Badge>
                <span className="text-muted-foreground">confidence {(p.confidence * 100).toFixed(0)}%</span>
                {p.low_confidence && <Badge variant="warn">low-conf</Badge>}
              </div>
              <pre className="whitespace-pre-wrap font-sans text-xs leading-relaxed text-foreground/90">
                {cleanText(p.text) || "(no text extracted)"}
              </pre>
            </div>
          );
        })}
      </div>
    </div>
  );
}
