"use client";
import { useMemo, useState } from "react";
import { diffWords } from "diff";
import { Loader2, Sparkles, Wand2 } from "lucide-react";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import type { DraftOut, MemoSection } from "@/lib/api";

interface Props {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  before: MemoSection[];
  after: MemoSection[];
  onSubmit: () => Promise<DraftOut | null>;
}

function DiffBlock({ before, after }: { before: string; after: string }) {
  const parts = diffWords(before || "", after || "");
  return (
    <div className="rounded border bg-muted/40 p-3 font-mono text-xs leading-relaxed">
      {parts.map((p, i) =>
        p.added ? (
          <span key={i} className="rounded bg-emerald-100 px-0.5 text-emerald-900">{p.value}</span>
        ) : p.removed ? (
          <span key={i} className="rounded bg-red-100 px-0.5 text-red-900 line-through">{p.value}</span>
        ) : (
          <span key={i}>{p.value}</span>
        )
      )}
    </div>
  );
}

export default function EditSubmitDialog({ open, onOpenChange, before, after, onSubmit }: Props) {
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState<DraftOut | null>(null);

  const changed = useMemo(() => {
    const out: { name: string; before: string; after: string }[] = [];
    const beforeBy: Record<string, MemoSection> = Object.fromEntries(before.map((s) => [s.name, s]));
    const afterBy: Record<string, MemoSection> = Object.fromEntries(after.map((s) => [s.name, s]));
    const all = Array.from(new Set([...before.map((s) => s.name), ...after.map((s) => s.name)]));
    for (const n of all) {
      const b = (beforeBy[n]?.text || "").trim();
      const a = (afterBy[n]?.text || "").trim();
      if (a !== b) out.push({ name: n, before: b, after: a });
    }
    return out;
  }, [before, after]);

  const submit = async () => {
    setBusy(true);
    try {
      const r = await onSubmit();
      setResult(r);
    } finally {
      setBusy(false);
    }
  };

  const learnedRules = useMemo(() => {
    const m = (result?.current_version?.metrics as any) || {};
    return (m.rules_learned as any[]) || [];
  }, [result]);

  const editsClassified = useMemo(() => {
    const m = (result?.current_version?.metrics as any) || {};
    return (m.edits_classified as { section: string; edit_type: string; rationale?: string }[]) || [];
  }, [result]);

  const factualOnly = useMemo(
    () => editsClassified.length > 0 && editsClassified.every((e) => e.edit_type === "factual" || e.edit_type === "noop"),
    [editsClassified]
  );

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="max-h-[80vh] overflow-y-auto">
        <DialogHeader>
          <DialogTitle className="flex items-center gap-2">
            <Wand2 className="h-4 w-4" /> Submit edits
          </DialogTitle>
          <DialogDescription>
            Review what changed, then submit. The system will diff, classify each change, mine reusable patterns, and
            update the playbook so future drafts apply them automatically.
          </DialogDescription>
        </DialogHeader>

        {result ? (
          <div className="space-y-3">
            <div className="rounded-md border bg-emerald-50 p-3 text-sm">
              <div className="font-medium text-emerald-900">
                Edits saved · version {result.current_version?.version_no}
              </div>
              <p className="text-emerald-800/90">
                {learnedRules.length} pattern{learnedRules.length === 1 ? "" : "s"} learned from your edits.
              </p>
            </div>

            {editsClassified.length > 0 && (
              <div className="space-y-2">
                <h4 className="text-sm font-medium">How the system classified each edit</h4>
                {editsClassified.map((e, i) => (
                  <div key={i} className="rounded-md border p-2 text-xs">
                    <div className="flex items-center gap-2">
                      <Badge variant="outline">{e.section}</Badge>
                      <Badge variant={e.edit_type === "factual" ? "warn" : "secondary"}>{e.edit_type}</Badge>
                    </div>
                    {e.rationale && <p className="mt-1 text-muted-foreground">{e.rationale}</p>}
                  </div>
                ))}
              </div>
            )}

            {factualOnly && learnedRules.length === 0 && (
              <div className="rounded-md border border-amber-300 bg-amber-50 p-3 text-xs text-amber-900">
                <p className="font-medium">No reusable rule generated.</p>
                <p className="mt-1">
                  Your edit added or corrected a <b>fact</b> rather than changing tone, terminology, or structure.
                  Factual edits aren&apos;t transferable to future drafts on different documents — they&apos;re instead
                  logged as a <i>retrieval signal</i> (i.e. the agent missed something it should have found in
                  the source). Try a terminology swap (e.g. &quot;the other party&quot; → &quot;Counterparty&quot;) or a structural
                  change (bullets ↔ prose) to teach the playbook a pattern.
                </p>
              </div>
            )}

            {learnedRules.length > 0 && (
              <div className="space-y-2">
                <h4 className="text-sm font-medium">Patterns learned</h4>
                {learnedRules.map((r: any) => (
                  <div key={r.id} className="rounded-md border p-3 text-sm">
                    <div className="flex items-center gap-2">
                      <Sparkles className="h-3.5 w-3.5 text-primary" />
                      <Badge variant="outline">{r.rule_type}</Badge>
                      <span className="font-mono text-[11px] text-muted-foreground">support {r.support_count} · conf {Number(r.confidence ?? 0).toFixed(2)}</span>
                    </div>
                    <p className="mt-1">{r.instruction}</p>
                  </div>
                ))}
              </div>
            )}
            <DialogFooter>
              <Button variant="outline" onClick={() => onOpenChange(false)}>Close</Button>
            </DialogFooter>
          </div>
        ) : (
          <div className="space-y-3">
            {changed.length === 0 ? (
              <p className="text-sm text-muted-foreground">No changes to submit.</p>
            ) : (
              changed.map((c) => (
                <div key={c.name} className="space-y-2">
                  <Badge variant="outline">{c.name}</Badge>
                  <DiffBlock before={c.before} after={c.after} />
                </div>
              ))
            )}
            <DialogFooter>
              <Button variant="ghost" onClick={() => onOpenChange(false)} disabled={busy}>Cancel</Button>
              <Button onClick={submit} disabled={busy || !changed.length}>
                {busy ? <Loader2 className="h-4 w-4 animate-spin" /> : "Submit & learn"}
              </Button>
            </DialogFooter>
          </div>
        )}
      </DialogContent>
    </Dialog>
  );
}
