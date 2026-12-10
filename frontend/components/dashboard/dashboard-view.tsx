"use client";

import * as React from "react";
import Link from "next/link";
import { CircleCheckIcon, FileTextIcon, TriangleAlertIcon, UsersIcon } from "lucide-react";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { buttonVariants } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { useLanguage } from "@/lib/i18n";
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
  const { t } = useLanguage();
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
        <h1 className="font-heading text-xl font-medium">{t("dashboardTitle")}</h1>
        <p className="text-sm text-muted-foreground">
          {t("dashboardDesc")}
        </p>
      </div>

      {error ? (
        <Alert variant="destructive">
          <AlertTitle>{t("error")}</AlertTitle>
          <AlertDescription>{error}</AlertDescription>
        </Alert>
      ) : null}

      {stats && byStatus ? (
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          <Stat
            label={t("statActiveCandidates")}
            value={stats.candidates}
            hint={t("hintArchivedExcluded")}
            icon={UsersIcon}
          />
          <Stat
            label={t("statDocuments")}
            value={stats.documents.total}
            hint={t("hintInProgress", { count: inProgress })}
            icon={FileTextIcon}
          />
          <Stat
            label={t("statSuccessRate")}
            value={finished ? `${Math.round((byStatus.done / finished) * 100)}%` : "—"}
            hint={finished ? t("hintSuccessRate", { done: byStatus.done, failed: byStatus.failed }) : t("hintNothingProcessed")}
            icon={CircleCheckIcon}
          />
          <Stat
            label={t("statNeedsAttention")}
            value={byStatus.failed}
            hint={t("hintNeedsAttention", { needsOcr: byStatus.needs_ocr })}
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
            <CardTitle>{t("pipelineTitle")}</CardTitle>
            <CardDescription>{t("pipelineDesc")}</CardDescription>
          </CardHeader>
          <CardContent>
            <div className="space-y-3">
              {STATUS_ORDER.map((status) => {
                const count = byStatus[status];
                const total = stats.documents.total;
                const percentage = total > 0 ? (count / total) * 100 : 0;
                const isFailed = status === "failed";
                const isDone = status === "done";
                const isActive = status === "queued" || status === "converting" || status === "converted" || status === "extracting";
                const isNeedsOcr = status === "needs_ocr";

                let barColor = "bg-secondary";
                let textColor = "text-foreground";
                if (isFailed) { barColor = "bg-destructive"; textColor = "text-destructive"; }
                else if (isDone) { barColor = "bg-primary"; textColor = "text-primary"; }
                else if (isNeedsOcr) { barColor = "bg-amber-500"; textColor = "text-amber-600 dark:text-amber-400"; }
                else if (isActive) { barColor = "bg-blue-500"; textColor = "text-blue-600 dark:text-blue-400"; }

                const statusKey = "status" + status.charAt(0).toUpperCase() + status.slice(1) + "Short";

                return (
                  <div key={status} className="flex items-center gap-3">
                    <Badge
                      variant={isFailed ? "destructive" : isDone ? "default" : isNeedsOcr ? "secondary" : "outline"}
                      className={textColor === "text-destructive" ? "text-destructive" : textColor === "text-primary" ? "text-primary" : ""}
                      style={{ backgroundColor: isFailed ? "hsl(var(--destructive) / 0.15)" : isDone ? "hsl(var(--primary) / 0.15)" : isNeedsOcr ? "hsl(43 96% 56% / 0.15)" : isActive ? "hsl(217 91% 60% / 0.15)" : "hsl(var(--secondary) / 0.15)", color: textColor }}
                    >
                      {t(statusKey)}
                    </Badge>
                    <div className="flex-1 h-2 bg-muted rounded-full overflow-hidden">
                      <div
                        className={barColor}
                        style={{ width: `${Math.max(percentage, count > 0 ? 2 : 0)}%`, height: "100%", transition: "width 0.3s ease" }}
                      />
                    </div>
                    <span className="font-mono text-sm font-medium w-10 text-right" style={{ color: textColor }}>
                      {count}
                    </span>
                  </div>
                );
              })}
            </div>
          </CardContent>
        </Card>
      ) : null}

      {/* Uploads over time chart */}
      <Card size="sm">
        <CardHeader>
          <CardTitle>{t("uploadsOverTimeTitle")}</CardTitle>
          <CardDescription>{t("uploadsOverTimeDesc")}</CardDescription>
        </CardHeader>
        <CardContent>
          <UploadsChart uploads={uploads} />
        </CardContent>
      </Card>

      {stats && byStatus ? (
        <div className="flex flex-wrap gap-2">
          <Link href="/candidates" className={buttonVariants({ variant: "outline", size: "sm" })}>
            {t("candidates")}
          </Link>
          <Link href="/documents" className={buttonVariants({ variant: "outline", size: "sm" })}>
            {t("documents")}
          </Link>
          <Link href="/workflow" className={buttonVariants({ variant: "outline", size: "sm" })}>
            {t("workflow")}
          </Link>
        </div>
      ) : null}
    </div>
  );
}
