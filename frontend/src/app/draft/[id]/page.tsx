"use client";
import { useCallback, useEffect, useRef, useState } from "react";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { Loader2, Send, RefreshCw, ChevronRight, FileText, AlertTriangle } from "lucide-react";
import { api, type DraftOut, type MemoSection } from "@/lib/api";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { CitationRenderer } from "@/components/draft/CitationRenderer";
import EvidencePanel from "@/components/draft/EvidencePanel";
import EditSubmitDialog from "@/components/draft/EditSubmitDialog";
import SourceViewer from "@/components/draft/SourceViewer";

export default function DraftWorkspace() {
  const params = useParams<{ id: string }>();
  const id = params.id;
  const router = useRouter();
  const [draft, setDraft] = useState<DraftOut | null>(null);
  const [editing, setEditing] = useState<MemoSection[] | null>(null);
  const [selected, setSelected] = useState<string | null>(null);
  const [submitOpen, setSubmitOpen] = useState(false);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState<{ status: number; message: string } | null>(null);
  const [rightTab, setRightTab] = useState<"evidence" | "source">("evidence");
  const [viewerDocId, setViewerDocId] = useState<string | null>(null);
  const [viewerPageNo, setViewerPageNo] = useState<number | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setLoadError(null);
    try {
      const d = await api.getDraft(id);
      setDraft(d);
      setEditing(d.current_version?.sections ? structuredClone(d.current_version.sections) : null);
      if (d.doc_ids?.[0]) setViewerDocId((cur) => cur || d.doc_ids[0]);
    } catch (e: any) {
      const msg = String(e?.message || e);
      // Format produced by `request` in lib/api.ts is "<status> <body>"
      const m = msg.match(/^(\d{3})\s/);
      setLoadError({ status: m ? Number(m[1]) : 0, message: msg });
      setDraft(null);
    } finally {
      setLoading(false);
    }
  }, [id]);

  useEffect(() => {
    load();
  }, [load]);

  useEffect(() => {
    function onKey(e: KeyboardEvent) {
      if ((e.metaKey || e.ctrlKey) && e.key === "Enter") {
        e.preventDefault();
        setSubmitOpen(true);
      }
    }
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, []);

  const sectionsLive = editing || draft?.current_version?.sections || [];

  // When a citation is clicked, also point the source viewer to that doc + page, flip the tab.
  const onMarker = useCallback(
    (chunkId: string) => {
      setSelected(chunkId);
      for (const sec of sectionsLive) {
        const c = sec.citations.find((x) => x.chunk_id === chunkId);
        if (c) {
          setViewerDocId(c.doc_id);
          setViewerPageNo(c.page_no || 1);
          setRightTab("source");
          break;
        }
      }
    },
    [sectionsLive]
  );

  const onSectionChange = (idx: number, text: string) => {
    setEditing((prev) => {
      if (!prev) return prev;
      const next = [...prev];
      next[idx] = { ...next[idx], text };
      return next;
    });
  };

  const submitEdits = async () => {
    if (!editing || !draft) return null;
    const md = `# Internal Case Memo\n\n${editing.map((s) => `## ${s.name}\n\n${s.text}\n`).join("\n")}`;
    const updated = await api.editDraft(draft.id, md, editing);
    setDraft(updated);
    // Re-sync the editing buffer to whatever the server actually persisted so the UI never
    // shows stale text after a submit. Without this, if the user navigated away and came
    // back, the in-memory `editing` could fall behind the new operator version.
    if (updated.current_version?.sections) {
      setEditing(structuredClone(updated.current_version.sections));
    }
    return updated;
  };

  if (!loading && loadError) {
    const isNotFound = loadError.status === 404;
    return (
      <div className="mx-auto max-w-xl rounded-lg border bg-card p-8 text-center">
        <AlertTriangle className="mx-auto h-10 w-10 text-amber-500" />
        <h2 className="mt-3 text-lg font-semibold">
          {isNotFound ? "This memo no longer exists" : "Couldn't load this memo"}
        </h2>
        <p className="mt-2 text-sm text-muted-foreground">
          {isNotFound
            ? "The draft was probably wiped by a `make clean` or the document set was deleted. Old bookmarks won't survive a reset."
            : `Server responded: ${loadError.message}`}
        </p>
        <div className="mt-5 flex justify-center gap-2">
          <Button asChild variant="outline">
            <Link href="/drafts">All memos</Link>
          </Button>
          <Button asChild>
            <Link href="/library">+ Create from library</Link>
          </Button>
        </div>
      </div>
    );
  }

  if (loading || !draft) {
    return (
      <div className="flex items-center gap-2 text-sm text-muted-foreground">
        <Loader2 className="h-4 w-4 animate-spin" /> Loading draft…
      </div>
    );
  }

  const version = draft.current_version!;
  const sections = editing || version.sections;
  const generatedBy = version.generated_by;
  const metrics = version.metrics as any;
  const grounded = Number(metrics?.groundedness ?? 1) * 100;
  const audit = Number(metrics?.total_audit_drops ?? 0);
  const e2eMs = Number(metrics?.e2e_ms ?? metrics?.duration_ms ?? 0);

  return (
    <div className="space-y-4">
      <header className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight">
            {draft.title || "Internal Case Memo"}
            <Badge variant="outline" className="ml-2 align-middle">v{version.version_no}</Badge>
            {generatedBy === "operator" ? (
              <Badge variant="good" className="ml-1 align-middle">operator</Badge>
            ) : (
              <Badge variant="secondary" className="ml-1 align-middle">agent</Badge>
            )}
          </h1>
          <p className="text-sm text-muted-foreground">
            {draft.doc_ids.length} source document(s) · {version.applied_rules.length} learned rules applied
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-3 text-xs text-muted-foreground">
          <span>Groundedness <b className="text-foreground">{grounded.toFixed(0)}%</b></span>
          <span>Audit drops <b className="text-foreground">{audit}</b></span>
          <span>Latency <b className="text-foreground">{(e2eMs / 1000).toFixed(1)}s</b></span>
          <Button variant="outline" size="sm" onClick={load}>
            <RefreshCw className="h-3.5 w-3.5" /> Reload
          </Button>
          <Button size="sm" onClick={() => setSubmitOpen(true)}>
            <Send className="h-3.5 w-3.5" /> Submit edits (⌘↵)
          </Button>
        </div>
      </header>

      {version.applied_rules.length > 0 && (
        <Card>
          <CardHeader>
            <CardTitle className="text-sm">Style rules applied to this draft</CardTitle>
          </CardHeader>
          <CardContent className="flex flex-wrap gap-2 pt-0">
            {version.applied_rules.map((r, i) => (
              <Badge key={i} variant="outline" className="text-xs">
                <ChevronRight className="h-3 w-3" /> {r.rule_type}: {r.instruction.slice(0, 110)}
              </Badge>
            ))}
          </CardContent>
        </Card>
      )}

      <div className="grid gap-4 lg:grid-cols-[1.25fr,1fr]">
        <div className="space-y-3">
          {sections.map((s, idx) => (
            <SectionCard
              key={s.name}
              section={s}
              onChange={(t) => onSectionChange(idx, t)}
              onMarker={onMarker}
              selectedChunkId={selected}
            />
          ))}
        </div>

        <aside className="lg:sticky lg:top-20 lg:h-[calc(100vh-6rem)] lg:overflow-y-auto">
          <Tabs value={rightTab} onValueChange={(v) => setRightTab(v as "evidence" | "source")}>
            <TabsList className="w-full">
              <TabsTrigger value="evidence" className="flex-1">
                Evidence ({sections.flatMap((s) => s.citations).length})
              </TabsTrigger>
              <TabsTrigger value="source" className="flex-1">
                <FileText className="mr-1 h-3.5 w-3.5" /> Source documents
              </TabsTrigger>
            </TabsList>
            <TabsContent value="evidence" className="mt-2">
              <EvidencePanel sections={sections} selectedChunkId={selected} />
            </TabsContent>
            <TabsContent value="source" className="mt-2">
              <SourceViewer
                docIds={draft.doc_ids}
                activeDocId={viewerDocId}
                activePageNo={viewerPageNo}
                onPickDoc={(id) => {
                  setViewerDocId(id);
                  setViewerPageNo(null);
                }}
              />
            </TabsContent>
          </Tabs>
        </aside>
      </div>

      <EditSubmitDialog
        open={submitOpen}
        onOpenChange={(o) => {
          setSubmitOpen(o);
          if (!o) router.refresh();
        }}
        before={version.sections}
        after={sections}
        onSubmit={submitEdits}
      />
    </div>
  );
}

function SectionCard({
  section,
  onChange,
  onMarker,
  selectedChunkId,
}: {
  section: MemoSection;
  onChange: (text: string) => void;
  onMarker: (chunkId: string) => void;
  selectedChunkId: string | null;
}) {
  const [mode, setMode] = useState<"preview" | "edit">("preview");
  const ref = useRef<HTMLTextAreaElement>(null);

  const enterEdit = () => {
    setMode("edit");
    setTimeout(() => {
      const el = ref.current;
      if (el) {
        el.focus();
        el.setSelectionRange(el.value.length, el.value.length);
      }
    }, 30);
  };

  return (
    <Card>
      <CardHeader className="flex flex-row items-center justify-between space-y-0 pb-2">
        <CardTitle className="text-base">{section.name}</CardTitle>
        <div className="flex items-center gap-1 text-xs">
          <Badge
            variant={
              selectedChunkId && section.citations.some((c) => c.chunk_id === selectedChunkId) ? "good" : "outline"
            }
          >
            {section.citations.length} citations
          </Badge>
          {mode === "preview" ? (
            <button
              className="rounded bg-accent px-2 py-0.5 hover:bg-primary hover:text-primary-foreground"
              onClick={enterEdit}
              title="Or double-click the section body"
            >
              ✎ edit
            </button>
          ) : (
            <button
              className="rounded bg-primary px-2 py-0.5 text-primary-foreground"
              onClick={() => setMode("preview")}
            >
              done
            </button>
          )}
        </div>
      </CardHeader>
      <CardContent>
        {mode === "preview" ? (
          <div
            className="section-body cursor-text rounded p-1 hover:bg-accent/30"
            onDoubleClick={enterEdit}
            title="Double-click to edit"
          >
            {section.text.trim() ? (
              <CitationRenderer text={section.text} onClickMarker={onMarker} selectedChunkId={selectedChunkId} />
            ) : (
              <span className="italic text-muted-foreground">
                (Empty — the agent didn't find supported evidence for this section. Double-click to add your own.)
              </span>
            )}
          </div>
        ) : (
          <textarea
            ref={ref}
            className="min-h-44 w-full rounded-md border bg-background p-3 font-mono text-sm focus:border-primary focus:outline-none focus:ring-2 focus:ring-primary/30"
            value={section.text}
            onChange={(e) => onChange(e.target.value)}
            placeholder="Edit the section… markdown supported. Use [doc:<doc_id>:p<page>:<chunk_id>] for citations."
          />
        )}
      </CardContent>
    </Card>
  );
}
