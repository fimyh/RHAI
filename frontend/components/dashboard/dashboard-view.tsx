"use client";

import * as React from "react";
import Link from "next/link";
import { CircleCheckIcon, FileTextIcon, TriangleAlertIcon, UsersIcon } from "lucide-react";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { buttonVariants } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import type { DocumentStatus } from "@/lib/documents";
import { type WorkflowStats, getWorkflowStats, getUploadsOverTime } from "@/lib/workflow";
import { UploadsChart, type UploadOverTime } from "@/components/chart-uploads";

const STATUS_ORDER: DocumentStatus[] = [
  "queued",
  "converting",
  "converted",
  "extracting",
  "done",
  "needs_ocr",
  "failed",
];

function Stat({
  label,
  value,
  hint,
  icon: Icon,
}: {
  label: string;
  value: React.ReactNode;
  hint: string;
  icon: React.ComponentType<{ className?: string }>;
}) {
  return (
    <Card size="sm">
      <CardContent className="flex flex-col gap-1">
        <span className="flex items-center gap-1.5 text-xs text-muted-foreground">
          <Icon className="size-3.5" aria-hidden="true" />
          {label}
        </span>
        <span className="font-heading text-2xl font-medium">{value}</span>
        <span className="text-xs text-muted-foreground">{hint}</span>
      </CardContent>
    </Card>
  );
}

export function DashboardView() {
  const [stats, setStats] = React.useState<WorkflowStats | null>(null);
  const [error, setError] = React.useState<string | null>(null);
  const [uploads, setUploads] = React.useState<UploadOverTime[]>([]);

  React.useEffect(() => {
    const controller = new AbortController();
    getWorkflowStats(controller.signal)
      .then(setStats)
      .catch((cause) => {
        if (controller.signal.aborted) return;
        setError(cause instanceof Error ? cause.message : "Failed to load the dashboard");
      });
    getUploadsOverTime(30, controller.signal)
      .then(setUploads)
      .catch((cause) => {
        if (controller.signal.aborted) return;
        console.error("Uploads over time error:", cause);
      });
    return () => controller.abort();
  }, []);

  const byStatus = stats?.documents.by_status;
  const finished = byStatus ? byStatus.done + byStatus.failed : 0;
  const inProgress = byStatus
    ? byStatus.queued + byStatus.converting + byStatus.converted + byStatus.extracting
    : 0;

  return (
    <div className="flex w-full flex-col gap-6 px-6 pt-4 pb-10">
      <div>
        <h1 className="font-heading text-xl font-medium">Dashboard</h1>
        <p className="text-sm text-muted-foreground">
          Live snapshot of the CV ingestion pipeline.
        </p>
      </div>

      {error ? (
        <Alert variant="destructive">
          <AlertTitle>Could not load the dashboard</AlertTitle>
          <AlertDescription>{error}</AlertDescription>
        </Alert>
      ) : null}

      {stats && byStatus ? (
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          <Stat
            label="Active candidates"
            value={stats.candidates}
            hint="archived excluded"
            icon={UsersIcon}
          />
          <Stat
            label="Documents"
            value={stats.documents.total}
            hint={`${inProgress} in progress`}
            icon={FileTextIcon}
          />
          <Stat
            label="Success rate"
            value={finished ? `${Math.round((byStatus.done / finished) * 100)}%` : "—"}
            hint={finished ? `${byStatus.done} done · ${byStatus.failed} failed` : "nothing processed yet"}
            icon={CircleCheckIcon}
          />
          <Stat
            label="Needs attention"
            value={byStatus.failed}
            hint={`${byStatus.needs_ocr} not enough text`}
            icon={TriangleAlertIcon}
          />
        </div>
      ) : !error ? (
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          {Array.from({ length: 4 }).map((_, i) => (
            <Skeleton key={i} className="h-24 rounded-xl" />
          ))}
        </div>
      ) : null}

      {stats && byStatus ? (
        <Card size="sm">
          <CardHeader>
            <CardTitle>Pipeline</CardTitle>
            <CardDescription>Documents per status, archived excluded.</CardDescription>
          </CardHeader>
          <CardContent className="grid grid-cols-2 gap-3 sm:grid-cols-4 lg:grid-cols-7">
            {STATUS_ORDER.map((status) => (
              <div key={status} className="flex flex-col items-start gap-1">
                <Badge
                  variant={
                    status === "failed" ? "destructive" : status === "done" ? "default" : "secondary"
                  }
                >
                  {status}
                </Badge>
                <span className="font-heading text-lg font-medium">{byStatus[status]}</span>
              </div>
            ))}
          </CardContent>
        </Card>
      ) : null}

      {/* Uploads over time chart */}
      <Card size="sm">
        <CardHeader>
          <CardTitle>Uploads over time</CardTitle>
          <CardDescription>Number of documents uploaded per day (last 30 days)</CardDescription>
        </CardHeader>
        <CardContent>
          <UploadsChart uploads={uploads} />
        </CardContent>
      </Card>

      {stats && byStatus ? (
        <div className="flex flex-wrap gap-2">
          <Link href="/candidates" className={buttonVariants({ variant: "outline", size: "sm" })}>
            Candidates
          </Link>
          <Link href="/documents" className={buttonVariants({ variant: "outline", size: "sm" })}>
            Documents
          </Link>
          <Link href="/workflow" className={buttonVariants({ variant: "outline", size: "sm" })}>
            Workflow log
          </Link>
        </div>
      ) : null}
    </div>
  );
}
