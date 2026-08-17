"use client";
import { useEffect, useMemo, useState } from "react";
import { useParams } from "next/navigation";
import { AlertTriangle, ScanText, FileText, Eye } from "lucide-react";
import { api, type DocumentDetail } from "@/lib/api";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";

const METHOD_LABELS: Record<string, string> = {
  pdf_text: "PDF text layer",
  tesseract: "Tesseract OCR",
  gemini_vision: "Gemini Vision",
  docx: "DOCX",
  image: "Image",
  text: "Plain text",
};

function MethodBadge({ m }: { m: string }) {
  const variant = m === "gemini_vision" ? "warn" : m === "tesseract" ? "secondary" : "outline";
  return <Badge variant={variant as any}>{METHOD_LABELS[m] || m}</Badge>;
}

export default function DocumentDetailPage() {
  const params = useParams<{ id: string }>();
  const id = params.id;
  const [doc, setDoc] = useState<DocumentDetail | null>(null);
  const [loadError, setLoadError] = useState<{ status: number; message: string } | null>(null);

  useEffect(() => {
    setLoadError(null);
    api.getDocument(id)
      .then(setDoc)
      .catch((e: any) => {
        const msg = String(e?.message || e);
        const m = msg.match(/^(\d{3})\s/);
        setLoadError({ status: m ? Number(m[1]) : 0, message: msg });
        setDoc(null);
      });
  }, [id]);

  const fields = useMemo(() => {
    if (!doc) return {} as Record<string, any>;
    return Object.fromEntries(doc.fields.map((f) => [f.field_name, f.value]));
  }, [doc]);

  if (loadError) {
    const isNotFound = loadError.status === 404;
    return (
      <div className="mx-auto max-w-xl rounded-lg border bg-card p-8 text-center">
        <h2 className="text-lg font-semibold">
          {isNotFound ? "This document no longer exists" : "Couldn't load this document"}
        </h2>
        <p className="mt-2 text-sm text-muted-foreground">
          {isNotFound
            ? "It was probably wiped by a `make clean` or deleted from the library."
            : `Server responded: ${loadError.message}`}
        </p>
        <a className="mt-4 inline-block text-sm underline" href="/library">
          ← Back to library
        </a>
      </div>
    );
  }

  if (!doc) return <p className="text-sm text-muted-foreground">Loading…</p>;

  return (
    <div className="grid gap-6 lg:grid-cols-[2fr,1fr]">
      <div className="space-y-4">
        <header className="flex items-center justify-between">
          <div>
            <h1 className="text-2xl font-semibold tracking-tight">{doc.filename}</h1>
            <p className="text-sm text-muted-foreground">
              {doc.page_count} pages · {doc.mime}
              {doc.doc_type ? ` · ${doc.doc_type}` : ""}
            </p>
          </div>
          {doc.low_conf_pages > 0 && (
            <Badge variant="warn">
              <AlertTriangle className="mr-1 h-3 w-3" /> {doc.low_conf_pages} low-confidence pages
            </Badge>
          )}
        </header>

        <Card>
          <CardHeader>
            <CardTitle className="text-base flex items-center gap-2">
              <FileText className="h-4 w-4" /> Source preview
            </CardTitle>
          </CardHeader>
          <CardContent>
            {doc.mime === "application/pdf" ? (
              <iframe src={api.rawDocumentUrl(doc.id)} className="h-[640px] w-full rounded border" />
            ) : doc.mime?.startsWith("image/") ? (
              // eslint-disable-next-line @next/next/no-img-element
              <img src={api.rawDocumentUrl(doc.id)} alt={doc.filename} className="max-h-[640px] rounded border" />
            ) : (
              <a className="underline" href={api.rawDocumentUrl(doc.id)}>
                Download {doc.filename}
              </a>
            )}
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle className="text-base flex items-center gap-2">
              <ScanText className="h-4 w-4" /> Extracted pages
            </CardTitle>
          </CardHeader>
          <CardContent className="space-y-4">
            {doc.pages.map((p) => (
              <div
                key={p.page_no}
                className={`rounded border p-3 ${p.low_confidence ? "border-amber-400 bg-amber-50/40" : ""}`}
              >
                <div className="mb-2 flex items-center gap-2 text-xs">
                  <Badge variant="outline">Page {p.page_no}</Badge>
                  <MethodBadge m={p.source_method} />
                  <span className="text-muted-foreground">confidence {(p.confidence * 100).toFixed(0)}%</span>
                  {p.low_confidence && <Badge variant="warn">low-conf</Badge>}
                </div>
                <pre className="whitespace-pre-wrap text-xs leading-relaxed text-foreground/90">{p.text}</pre>
              </div>
            ))}
          </CardContent>
        </Card>
      </div>

      <aside className="space-y-4">
        <Card>
          <CardHeader>
            <CardTitle className="text-base flex items-center gap-2">
              <Eye className="h-4 w-4" /> Extracted fields
            </CardTitle>
          </CardHeader>
          <CardContent className="space-y-3 text-sm">
            {fields.summary && (
              <div>
                <div className="text-xs uppercase text-muted-foreground">Summary</div>
                <p>{String(fields.summary)}</p>
              </div>
            )}
            <FieldList label="Parties" items={(fields.parties as any[]) || []} renderer={(p: any) => `${p.name}${p.role ? ` (${p.role})` : ""}`} />
            <FieldList label="Dates" items={(fields.dates as any[]) || []} renderer={(d: any) => `${d.raw}${d.label ? ` — ${d.label}` : ""}`} />
            <FieldList
              label="Monetary"
              items={(fields.monetary_amounts as any[]) || []}
              renderer={(m: any) => `${m.raw}${m.label ? ` — ${m.label}` : ""}`}
            />
            <FieldList label="Jurisdictions" items={(fields.jurisdictions as any[]) || []} renderer={(j: any) => String(j)} />
            <FieldList
              label="Clauses"
              items={(fields.clause_spans as any[]) || []}
              renderer={(c: any) => `${c.title}: ${c.summary}`}
            />
          </CardContent>
        </Card>
      </aside>
    </div>
  );
}

function FieldList<T>({ label, items, renderer }: { label: string; items: T[]; renderer: (x: T) => string }) {
  if (!items?.length) return null;
  return (
    <div>
      <div className="text-xs uppercase text-muted-foreground">{label}</div>
      <ul className="mt-1 list-disc space-y-0.5 pl-5">
        {items.map((x, i) => (
          <li key={i}>{renderer(x)}</li>
        ))}
      </ul>
    </div>
  );
}
