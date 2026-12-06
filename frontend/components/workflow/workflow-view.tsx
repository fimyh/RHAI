"use client";

import * as React from "react";
import { useRouter } from "next/navigation";
import { RefreshCwIcon } from "lucide-react";
import { useSession } from "@/components/app-shell";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import {
  type WorkflowLog,
  type WorkflowStats,
  getWorkflowStats,
  listWorkflowLogs,
} from "@/lib/workflow";

function duration(ms: number | null | undefined): string {
  if (ms == null) return "—";
  return ms < 1000 ? `${ms} ms` : `${(ms / 1000).toFixed(1)} s`;
}

function Stat({ label, value, hint }: { label: string; value: React.ReactNode; hint?: string }) {
  return (
    <Card size="sm">
      <CardContent className="flex flex-col gap-1">
        <span className="text-xs text-muted-foreground">{label}</span>
        <span className="font-heading text-2xl font-medium">{value}</span>
        {hint ? <span className="text-xs text-muted-foreground">{hint}</span> : null}
      </CardContent>
    </Card>
  );
}

export function WorkflowView() {
  const router = useRouter();
  const session = useSession();
  const canView = (session?.permissions ?? []).includes("view_workflow");
  const [stats, setStats] = React.useState<WorkflowStats | null>(null);
  const [logs, setLogs] = React.useState<WorkflowLog[]>([]);
  const [documentId, setDocumentId] = React.useState("");
  const [loading, setLoading] = React.useState(true);
  const [error, setError] = React.useState<string | null>(null);

  const load = React.useCallback(async (filter: string, signal?: AbortSignal) => {
    setLoading(true);
    setError(null);
    try {
      const [nextStats, nextLogs] = await Promise.all([
        getWorkflowStats(signal),
        listWorkflowLogs(filter, signal),
      ]);
      setStats(nextStats);
      setLogs(nextLogs);
    } catch (cause) {
      if (signal?.aborted) return;
      setError(cause instanceof Error ? cause.message : "Failed to load workflow");
    } finally {
      if (!signal?.aborted) setLoading(false);
    }
  }, []);

  React.useEffect(() => {
    if (!canView) {
      router.replace("/dashboard");
      return;
    }
    const controller = new AbortController();
    void load("", controller.signal);
    return () => controller.abort();
  }, [canView, load, router]);

  const byStatus = stats?.documents.by_status;

  if (!session || !canView) {
    return (
      <div className="px-6 pt-4 text-sm text-muted-foreground">Admins only. Redirecting.</div>
    );
  }

  return (
    <div className="flex w-full flex-col gap-6 px-6 pt-4 pb-10">
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <Stat
          label="Documents"
          value={stats?.documents.total ?? "—"}
          hint={byStatus ? `done ${byStatus.done} · needs_ocr ${byStatus.needs_ocr}` : undefined}
        />
        <Stat
          label="Candidates"
          value={stats?.candidates ?? "—"}
          hint="active, archived excluded"
        />
        <Stat
          label="Workflow events"
          value={stats?.events ?? "—"}
          hint={stats ? `${stats.failures} failed` : undefined}
        />
        <Stat
          label="Avg duration"
          value={stats ? duration(stats.avg_duration_ms.extract) : "—"}
          hint={stats ? `extract · convert ${duration(stats.avg_duration_ms.convert)}` : undefined}
        />
      </div>

      <Card className="border-transparent bg-transparent shadow-none ring-0">
        <CardHeader>
          <CardTitle>Workflow log</CardTitle>
          <CardDescription>
            Every pipeline step, newest first. Filter by the document ID from the Documents page.
          </CardDescription>
        </CardHeader>
        <CardContent className="flex flex-col gap-4">
          {error ? (
            <Alert variant="destructive">
              <AlertTitle>Could not load the workflow log</AlertTitle>
              <AlertDescription>{error}</AlertDescription>
            </Alert>
          ) : null}

          <form
            className="flex flex-wrap items-center gap-2"
            onSubmit={(event) => {
              event.preventDefault();
              void load(documentId);
            }}
          >
            <Input
              className="max-w-sm"
              placeholder="Filter by document ID"
              value={documentId}
              onChange={(event) => setDocumentId(event.target.value)}
            />
            <Button type="submit" variant="outline" size="sm" disabled={loading}>
              Filter
            </Button>
            <Button
              type="button"
              variant="ghost"
              size="sm"
              disabled={loading}
              onClick={() => {
                setDocumentId("");
                void load("");
              }}
            >
              <RefreshCwIcon data-icon="inline-start" />
              Refresh
            </Button>
          </form>

          <div className="overflow-hidden rounded-md border">
            <Table className="table-fixed">
              <TableHeader>
                <TableRow>
                  <TableHead className="w-[20%]">When</TableHead>
                  <TableHead className="w-[22%]">Document</TableHead>
                  <TableHead className="w-[14%]">Pipeline</TableHead>
                  <TableHead className="w-[14%]">Step</TableHead>
                  <TableHead className="w-[14%]">Status</TableHead>
                  <TableHead className="w-[16%]">Duration</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {loading ? (
                  Array.from({ length: 5 }).map((_, i) => (
                    <TableRow key={`skeleton-${i}`}>
                      {Array.from({ length: 6 }).map((__, j) => (
                        <TableCell key={j}>
                          <Skeleton className="h-5 w-full max-w-[120px]" />
                        </TableCell>
                      ))}
                    </TableRow>
                  ))
                ) : logs.length === 0 ? (
                  <TableRow>
                    <TableCell colSpan={6} className="h-24 text-center text-muted-foreground">
                      No workflow events match.
                    </TableCell>
                  </TableRow>
                ) : (
                  logs.map((log, i) => (
                    <TableRow key={`${log.document_id}-${log.pipeline}-${log.step}-${log.at}-${i}`}>
                      <TableCell className="text-muted-foreground">
                        {new Date(log.at).toLocaleString()}
                      </TableCell>
                      <TableCell
                        className="truncate font-mono text-xs text-muted-foreground"
                        title={log.document_id}
                      >
                        {log.document_id}
                      </TableCell>
                      <TableCell>{log.pipeline ?? "—"}</TableCell>
                      <TableCell>{log.step}</TableCell>
                      <TableCell>
                        <Badge
                          variant={log.status === "failed" ? "destructive" : "secondary"}
                          title={log.error ?? log.reason ?? undefined}
                        >
                          {log.status}
                        </Badge>
                      </TableCell>
                      <TableCell>{duration(log.duration_ms)}</TableCell>
                    </TableRow>
                  ))
                )}
              </TableBody>
            </Table>
          </div>
        </CardContent>
      </Card>
    </div>
  );
}
