"use client";
import { useEffect, useMemo, useState } from "react";
import { useRouter } from "next/navigation";
import Link from "next/link";
import { CheckCircle2, AlertCircle, FileText, Image as ImageIcon, FileSpreadsheet, Trash2 } from "lucide-react";
import { api, type DocumentOut } from "@/lib/api";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { relativeTime } from "@/lib/utils";

function fileIcon(mime: string) {
  if (mime?.includes("pdf")) return <FileText className="h-4 w-4" />;
  if (mime?.startsWith("image/")) return <ImageIcon className="h-4 w-4" />;
  return <FileSpreadsheet className="h-4 w-4" />;
}

export default function LibraryPage() {
  const [docs, setDocs] = useState<DocumentOut[]>([]);
  const [picked, setPicked] = useState<Set<string>>(new Set());
  const [busy, setBusy] = useState(false);
  const router = useRouter();

  useEffect(() => {
    let alive = true;
    const tick = async () => {
      try {
        const list = await api.listDocuments();
        if (alive) setDocs(list);
      } catch {}
    };
    tick();
    const id = setInterval(tick, 4000);
    return () => {
      alive = false;
      clearInterval(id);
    };
  }, []);

  const ready = useMemo(() => docs.filter((d) => d.status === "done"), [docs]);
  const ingesting = useMemo(() => docs.filter((d) => d.status !== "done" && d.status !== "failed"), [docs]);

  const toggle = (id: string) =>
    setPicked((p) => {
      const next = new Set(p);
      next.has(id) ? next.delete(id) : next.add(id);
      return next;
    });

  const createMemo = async () => {
    if (!picked.size) return;
    setBusy(true);
    try {
      const draft = await api.createDraft(Array.from(picked), `Memo — ${new Date().toLocaleString()}`);
      router.push(`/draft/${draft.id}`);
    } catch (e: any) {
      alert(e.message || "draft failed");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="space-y-6">
      <div className="flex items-end justify-between">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight">Library</h1>
          <p className="text-sm text-muted-foreground">
            {docs.length} document(s) total · {ready.length} ready · {ingesting.length} ingesting
          </p>
        </div>
        <div className="flex gap-2">
          <Button asChild variant="outline">
            <Link href="/upload">Upload</Link>
          </Button>
          <Button onClick={createMemo} disabled={busy || picked.size === 0}>
            Create memo {picked.size ? `from ${picked.size}` : ""}
          </Button>
        </div>
      </div>

      <Card>
        <CardHeader>
          <CardTitle className="text-base">Ready</CardTitle>
        </CardHeader>
        <CardContent className="space-y-2">
          {ready.length === 0 && (
            <p className="text-sm text-muted-foreground">
              No documents yet — head to <Link href="/upload" className="underline">Upload</Link>.
            </p>
          )}
          {ready.map((d) => (
            <div
              key={d.id}
              className="flex items-center justify-between gap-3 rounded-md border p-3 hover:bg-accent/40"
            >
              <label className="flex flex-1 cursor-pointer items-center gap-3">
                <input
                  type="checkbox"
                  checked={picked.has(d.id)}
                  onChange={() => toggle(d.id)}
                  className="h-4 w-4 rounded"
                />
                {fileIcon(d.mime)}
                <Link href={`/docs/${d.id}`} className="font-medium hover:underline">
                  {d.filename}
                </Link>
              </label>
              <div className="flex items-center gap-2 text-xs text-muted-foreground">
                {d.doc_type && <Badge variant="outline">{d.doc_type}</Badge>}
                <span>{d.page_count} pages</span>
                {d.low_conf_pages > 0 && <Badge variant="warn">{d.low_conf_pages} low-conf</Badge>}
                <CheckCircle2 className="h-4 w-4 text-emerald-500" />
                <span>{relativeTime(d.created_at)}</span>
                <button
                  type="button"
                  aria-label={`Delete ${d.filename}`}
                  className="rounded p-1 text-muted-foreground hover:bg-destructive/10 hover:text-destructive"
                  onClick={async () => {
                    if (!confirm(`Delete "${d.filename}"? This removes its chunks and vector entries too.`)) return;
                    try {
                      await api.deleteDocument(d.id);
                      setDocs((prev) => prev.filter((x) => x.id !== d.id));
                      setPicked((p) => {
                        const n = new Set(p);
                        n.delete(d.id);
                        return n;
                      });
                    } catch (e: any) {
                      alert(e.message || "delete failed");
                    }
                  }}
                >
                  <Trash2 className="h-4 w-4" />
                </button>
              </div>
            </div>
          ))}
        </CardContent>
      </Card>

      {ingesting.length > 0 && (
        <Card>
          <CardHeader>
            <CardTitle className="text-base">Ingesting</CardTitle>
          </CardHeader>
          <CardContent className="space-y-2">
            {ingesting.map((d) => (
              <div key={d.id} className="flex items-center justify-between rounded-md border p-3">
                <div className="flex items-center gap-3">
                  {fileIcon(d.mime)}
                  <span className="font-medium">{d.filename}</span>
                </div>
                <Badge variant="secondary">{d.stage}</Badge>
              </div>
            ))}
          </CardContent>
        </Card>
      )}

      {docs.some((d) => d.status === "failed") && (
        <Card>
          <CardHeader>
            <CardTitle className="text-base flex items-center gap-2 text-destructive">
              <AlertCircle className="h-4 w-4" /> Failed
            </CardTitle>
          </CardHeader>
          <CardContent className="space-y-2">
            {docs
              .filter((d) => d.status === "failed")
              .map((d) => (
                <div key={d.id} className="rounded-md border p-3">
                  <div className="font-medium">{d.filename}</div>
                  {d.error && <p className="mt-1 text-xs text-destructive">{d.error}</p>}
                </div>
              ))}
          </CardContent>
        </Card>
      )}
    </div>
  );
}
