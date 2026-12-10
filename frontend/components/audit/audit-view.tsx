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
import { useLanguage } from "@/lib/i18n";
import { type AuditEntry, listAuditLogs } from "@/lib/audit";

export function AuditView() {
  const router = useRouter();
  const session = useSession();
  const { t } = useLanguage();
  const canView = (session?.permissions ?? []).includes("manage_users");
  const [entries, setEntries] = React.useState<AuditEntry[]>([]);
  const [username, setUsername] = React.useState("");
  const [loading, setLoading] = React.useState(true);
  const [error, setError] = React.useState<string | null>(null);

  const load = React.useCallback(async (filter: string, signal?: AbortSignal) => {
    setLoading(true);
    setError(null);
    try {
      setEntries(await listAuditLogs(filter, signal));
    } catch (cause) {
      if (signal?.aborted) return;
      setError(cause instanceof Error ? cause.message : "Failed to load the audit log");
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

  if (!session || !canView) {
    return (
      <div className="px-6 pt-4 text-sm text-muted-foreground">{t("auditAdminsOnly")}</div>
    );
  }

  return (
    <div className="flex w-full flex-col gap-6 px-6 pt-4 pb-10">
      <Card className="border-transparent bg-transparent shadow-none ring-0">
        <CardHeader>
          <CardTitle>{t("auditTitle")}</CardTitle>
          <CardDescription>
            {t("auditDesc")}
          </CardDescription>
        </CardHeader>
        <CardContent className="flex flex-col gap-4">
          {error ? (
            <Alert variant="destructive">
              <AlertTitle>{t("error")}</AlertTitle>
              <AlertDescription>{error}</AlertDescription>
            </Alert>
          ) : null}

          <form
            className="flex flex-wrap items-center gap-2"
            onSubmit={(event) => {
              event.preventDefault();
              void load(username);
            }}
          >
            <Input
              className="max-w-sm"
              placeholder={t("auditFilterPlaceholder")}
              value={username}
              onChange={(event) => setUsername(event.target.value)}
            />
            <Button type="submit" variant="outline" size="sm" disabled={loading}>
              {t("auditFilterBtn")}
            </Button>
            <Button
              type="button"
              variant="ghost"
              size="icon"
              disabled={loading}
              onClick={() => {
                setUsername("");
                void load("");
              }}
              aria-label={t("auditRefreshBtn")}
            >
              <RefreshCwIcon />
            </Button>
          </form>

          <div className="overflow-hidden rounded-md border">
            <Table className="table-fixed">
              <TableHeader>
                <TableRow>
                  <TableHead className="w-[20%]">{t("auditTableWhen")}</TableHead>
                  <TableHead className="w-[16%]">{t("auditTableUser")}</TableHead>
                  <TableHead className="w-[10%]">{t("auditTableRole")}</TableHead>
                  <TableHead className="w-[34%]">{t("auditTableAction")}</TableHead>
                  <TableHead className="w-[10%]">{t("auditTableStatus")}</TableHead>
                  <TableHead className="w-[10%]">{t("auditTableIp")}</TableHead>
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
                ) : entries.length === 0 ? (
                  <TableRow>
                    <TableCell colSpan={6} className="h-24 text-center text-muted-foreground">
                      {t("auditNoActions")}
                    </TableCell>
                  </TableRow>
                ) : (
                  entries.map((entry, i) => (
                    <TableRow key={`${entry.at}-${entry.username}-${i}`}>
                      <TableCell className="text-muted-foreground">
                        {new Date(entry.at).toLocaleString()}
                      </TableCell>
                      <TableCell>{entry.username}</TableCell>
                      <TableCell className="text-muted-foreground">{entry.role ?? "—"}</TableCell>
                      <TableCell className="truncate font-mono text-xs" title={`${entry.method} ${entry.path}`}>
                        {entry.method} {entry.path}
                      </TableCell>
                      <TableCell>
                        <Badge variant={entry.status >= 400 ? "destructive" : "secondary"}>
                          {entry.status}
                        </Badge>
                      </TableCell>
                      <TableCell className="text-muted-foreground">{entry.ip ?? "—"}</TableCell>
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
