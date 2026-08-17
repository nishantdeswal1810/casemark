"use client";
import { useEffect, useState } from "react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { api } from "@/lib/api";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";

export default function MetricsPage() {
  const [summary, setSummary] = useState<any>(null);
  const [series, setSeries] = useState<any[]>([]);
  const [runs, setRuns] = useState<any[]>([]);
  const [busy, setBusy] = useState(false);

  const load = async () => {
    const [s, d, r] = await Promise.all([
      api.metricsSummary(),
      api.editDistanceSeries(),
      api.evalRuns(),
    ]);
    setSummary(s);
    setSeries(d.series);
    setRuns(r);
  };

  useEffect(() => {
    load();
  }, []);

  const triggerEval = async () => {
    setBusy(true);
    try {
      await api.triggerEval();
      setTimeout(load, 2000);
    } finally {
      setBusy(false);
    }
  };

  if (!summary) return <p className="text-sm text-muted-foreground">Loading…</p>;

  const latency = Object.entries(summary.stage_latency_p50_ms || {}).map(([stage, p50]: any) => ({
    stage,
    p50: Number(p50),
    p95: Number(summary.stage_latency_p95_ms?.[stage] ?? 0),
  }));

  const methodDist = Object.entries(summary.documents?.by_source_method || {}).map(([method, count]: any) => ({
    method,
    count,
  }));

  return (
    <div className="space-y-6">
      <header className="flex items-end justify-between">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight">Metrics</h1>
          <p className="text-sm text-muted-foreground">
            Per-stage latency, ingestion routing distribution, retrieval quality, and the operator edit-distance trend.
          </p>
        </div>
        <Button onClick={triggerEval} disabled={busy} variant="outline">
          {busy ? "Running eval…" : "Run eval suite"}
        </Button>
      </header>

      <div className="grid gap-3 md:grid-cols-4">
        <Tile label="Documents" value={summary.documents?.total ?? 0} />
        <Tile label="Done" value={(summary.documents?.by_status?.done ?? 0)} />
        <Tile label="Low-conf method (vision)" value={summary.documents?.by_source_method?.gemini_vision ?? 0} />
        <Tile label="Eval runs" value={runs.length} />
      </div>

      <Tabs defaultValue="latency">
        <TabsList>
          <TabsTrigger value="latency">Latency</TabsTrigger>
          <TabsTrigger value="routing">Routing</TabsTrigger>
          <TabsTrigger value="edit">Edit-distance trend</TabsTrigger>
          <TabsTrigger value="eval">Eval runs</TabsTrigger>
        </TabsList>

        <TabsContent value="latency">
          <Card>
            <CardHeader><CardTitle className="text-base">Stage latency (ms)</CardTitle></CardHeader>
            <CardContent>
              <ResponsiveContainer width="100%" height={280}>
                <BarChart data={latency}>
                  <CartesianGrid strokeDasharray="3 3" />
                  <XAxis dataKey="stage" />
                  <YAxis />
                  <Tooltip />
                  <Bar dataKey="p50" fill="#0f172a" />
                  <Bar dataKey="p95" fill="#64748b" />
                </BarChart>
              </ResponsiveContainer>
            </CardContent>
          </Card>
        </TabsContent>

        <TabsContent value="routing">
          <Card>
            <CardHeader><CardTitle className="text-base">Pages by extraction method</CardTitle></CardHeader>
            <CardContent>
              <ResponsiveContainer width="100%" height={280}>
                <BarChart data={methodDist}>
                  <CartesianGrid strokeDasharray="3 3" />
                  <XAxis dataKey="method" />
                  <YAxis />
                  <Tooltip />
                  <Bar dataKey="count" fill="#0f172a" />
                </BarChart>
              </ResponsiveContainer>
            </CardContent>
          </Card>
        </TabsContent>

        <TabsContent value="edit">
          <Card>
            <CardHeader><CardTitle className="text-base">Normalised edit distance per submission</CardTitle></CardHeader>
            <CardContent>
              <ResponsiveContainer width="100%" height={280}>
                <LineChart data={series}>
                  <CartesianGrid strokeDasharray="3 3" />
                  <XAxis dataKey="n" />
                  <YAxis domain={[0, 1]} />
                  <Tooltip />
                  <Line type="monotone" dataKey="edit_distance" stroke="#0f172a" dot={false} strokeWidth={2} />
                </LineChart>
              </ResponsiveContainer>
              <p className="mt-2 text-xs text-muted-foreground">
                Lower means operators changed less. A downward trend over time suggests the playbook is doing its job.
              </p>
            </CardContent>
          </Card>
        </TabsContent>

        <TabsContent value="eval">
          <div className="space-y-2">
            {runs.length === 0 && (
              <p className="text-sm text-muted-foreground">No eval runs yet. Press <b>Run eval suite</b>.</p>
            )}
            {runs.map((r) => (
              <Card key={r.id}>
                <CardHeader className="pb-2">
                  <CardTitle className="text-sm">
                    <Badge variant="outline" className="mr-2">{r.stage}</Badge>
                    {new Date(r.started_at).toLocaleString()}
                  </CardTitle>
                </CardHeader>
                <CardContent>
                  <div className="grid grid-cols-2 gap-2 text-xs md:grid-cols-3">
                    {r.metrics?.map((m: any) => (
                      <div key={m.metric_name} className="rounded border p-2">
                        <div className="text-muted-foreground">{m.metric_name}</div>
                        <div className="font-mono">{Number(m.value).toFixed(4)}</div>
                      </div>
                    ))}
                  </div>
                </CardContent>
              </Card>
            ))}
          </div>
        </TabsContent>
      </Tabs>
    </div>
  );
}

function Tile({ label, value }: { label: string; value: number | string }) {
  return (
    <Card>
      <CardContent className="p-4">
        <div className="text-xs text-muted-foreground">{label}</div>
        <div className="text-2xl font-semibold">{value}</div>
      </CardContent>
    </Card>
  );
}
