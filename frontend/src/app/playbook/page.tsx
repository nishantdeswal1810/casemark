"use client";
import { useEffect, useState } from "react";
import { Sparkles } from "lucide-react";
import { api, type PlaybookRule } from "@/lib/api";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Switch } from "@/components/ui/switch";
import { relativeTime } from "@/lib/utils";

export default function PlaybookPage() {
  const [rules, setRules] = useState<PlaybookRule[]>([]);

  useEffect(() => {
    api.listRules().then(setRules).catch(() => setRules([]));
  }, []);

  const onToggle = async (id: string, enabled: boolean) => {
    const next = await api.toggleRule(id, enabled);
    setRules((p) => p.map((r) => (r.id === id ? next : r)));
  };

  return (
    <div className="space-y-4">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight">Playbook</h1>
        <p className="text-sm text-muted-foreground">
          Rules mined from operator edits. The drafter only applies rules whose confidence has crossed the threshold
          (support ≥ 2). Toggle off to disable.
        </p>
      </div>
      <div className="grid gap-3 md:grid-cols-2">
        {rules.length === 0 && (
          <p className="text-sm text-muted-foreground">No rules learned yet. Edit a draft to start building the playbook.</p>
        )}
        {rules.map((r) => (
          <Card key={r.id}>
            <CardHeader className="flex flex-row items-center justify-between space-y-0 pb-2">
              <CardTitle className="text-sm flex items-center gap-2">
                <Sparkles className="h-3.5 w-3.5 text-primary" />
                <Badge variant="outline">{r.rule_type}</Badge>
              </CardTitle>
              <Switch checked={r.enabled} onCheckedChange={(v) => onToggle(r.id, v)} />
            </CardHeader>
            <CardContent className="space-y-2">
              <p className="text-sm">{r.instruction}</p>
              <div className="flex flex-wrap items-center gap-2 text-xs text-muted-foreground">
                <Badge variant="secondary">support {r.support_count}</Badge>
                <Badge variant="secondary">confidence {r.confidence.toFixed(2)}</Badge>
                {(r.scope as any)?.draft_type && (
                  <Badge variant="outline">{(r.scope as any).draft_type}</Badge>
                )}
                {(r.scope as any)?.section && <Badge variant="outline">{(r.scope as any).section}</Badge>}
                {r.last_used_at && <span>used {relativeTime(r.last_used_at)}</span>}
              </div>
              {!!r.examples?.length && (
                <details className="text-xs text-muted-foreground">
                  <summary className="cursor-pointer">examples ({r.examples.length})</summary>
                  <div className="mt-1 space-y-1">
                    {(r.examples as any[]).slice(-3).map((ex, i) => (
                      <div key={i} className="rounded border bg-muted/40 p-2 font-mono text-[11px]">
                        <div className="text-red-700 line-through">{ex.original}</div>
                        <div className="text-emerald-700">{ex.edited}</div>
                      </div>
                    ))}
                  </div>
                </details>
              )}
            </CardContent>
          </Card>
        ))}
      </div>
    </div>
  );
}
