"use client";

import * as React from "react";
import {
  CircleCheckIcon,
  DownloadIcon,
  LoaderCircleIcon,
  RefreshCwIcon,
  TriangleAlertIcon,
} from "lucide-react";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button, buttonVariants } from "@/components/ui/button";
import { Card, CardAction, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { type DocumentResponse, listDocuments } from "@/lib/documents";
import { useSession } from "@/components/app-shell";

function StatusBadge({ doc }: { doc: DocumentResponse }) {
  const variant =
    doc.status === "done"
      ? "default"
      : doc.status === "failed" || doc.status === "needs_ocr"
        ? "destructive"
        : "secondary";
  const Icon =
    doc.status === "done"
      ? CircleCheckIcon
      : doc.status === "failed" || doc.status === "needs_ocr"
        ? TriangleAlertIcon
        : LoaderCircleIcon;
  return (
    <Badge variant={variant} title={doc.error ?? undefined}>
      <Icon className="size-3.5" aria-hidden="true" />
      {doc.status}
    </Badge>
  );
}

export function DocumentsTable() {
  const canDownload = (useSession()?.permissions ?? []).includes("view_pii");
  const [docs, setDocs] = React.useState<DocumentResponse[]>([]);
  const [error, setError] = React.useState<string | null>(null);
  const [loading, setLoading] = React.useState(true);

  const load = React.useCallback(async (signal?: AbortSignal) => {
    setLoading(true);
    setError(null);
    try {
      setDocs(await listDocuments(signal));
    } catch (cause) {
      if (signal?.aborted) return;
      setError(cause instanceof Error ? cause.message : "Failed to load documents");
    } finally {
      if (!signal?.aborted) setLoading(false);
    }
  }, []);

  React.useEffect(() => {
    const controller = new AbortController();
    void load(controller.signal);
    return () => controller.abort();
  }, [load]);

  return (
    <Card className="border-transparent bg-transparent shadow-none ring-0">
      <CardHeader>
        <CardTitle>Documents</CardTitle>
        <CardDescription>Uploaded PDFs and their pipeline status, newest first.</CardDescription>
        <CardAction>
          <Button variant="outline" size="sm" onClick={() => void load()} disabled={loading}>
            <RefreshCwIcon data-icon="inline-start" />
            Refresh
          </Button>
        </CardAction>
      </CardHeader>
      <CardContent className="flex flex-col gap-4">
        {error ? (
          <Alert variant="destructive">
            <AlertTitle>Could not load documents</AlertTitle>
            <AlertDescription>{error}</AlertDescription>
          </Alert>
        ) : null}

        <div className="overflow-hidden rounded-md border">
          <Table className="table-fixed">
            <TableHeader>
              <TableRow>
                <TableHead className="w-[30%]">File</TableHead>
                <TableHead className="w-[18%]">Status</TableHead>
                <TableHead className="w-[10%]">Tokens</TableHead>
                <TableHead className="w-[16%]">Retained until</TableHead>
                <TableHead className="w-[18%]">ID</TableHead>
                <TableHead className="w-[8%]">Actions</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {loading ? (
                Array.from({ length: 5 }).map((_, i) => (
                  <TableRow key={`skeleton-${i}`}>
                    <TableCell><Skeleton className="h-5 w-full max-w-[180px]" /></TableCell>
                    <TableCell><Skeleton className="h-5 w-full max-w-[100px]" /></TableCell>
                    <TableCell><Skeleton className="h-5 w-full max-w-[60px]" /></TableCell>
                    <TableCell><Skeleton className="h-5 w-full max-w-[90px]" /></TableCell>
                    <TableCell><Skeleton className="h-5 w-full max-w-[140px]" /></TableCell>
                    <TableCell><Skeleton className="size-7" /></TableCell>
                  </TableRow>
                ))
              ) : docs.length === 0 ? (
                <TableRow>
                  <TableCell colSpan={6} className="h-24 text-center text-muted-foreground">
                    No documents yet. Use Upload to add one.
                  </TableCell>
                </TableRow>
              ) : (
                docs.map((doc) => (
                  <TableRow key={doc.id}>
                    <TableCell className="font-medium">{doc.original_filename ?? "—"}</TableCell>
                    <TableCell><StatusBadge doc={doc} /></TableCell>
                    <TableCell>{doc.tokens_used}</TableCell>
                    <TableCell className="text-muted-foreground">
                      {doc.retention_until ? new Date(doc.retention_until).toLocaleDateString() : "—"}
                    </TableCell>
                    <TableCell className="truncate font-mono text-xs text-muted-foreground" title={doc.id}>
                      {doc.id}
                    </TableCell>
                    <TableCell>
                      {canDownload ? (
                        <a
                          className={buttonVariants({ variant: "ghost", size: "icon-sm" })}
                          href={`/api/documents/${encodeURIComponent(doc.id)}/download`}
                          download
                          aria-label={`Download ${doc.original_filename ?? "PDF"}`}
                          title="Download PDF"
                        >
                          <DownloadIcon />
                        </a>
                      ) : (
                        <span className="text-muted-foreground text-xs">Hidden</span>
                      )}
                    </TableCell>
                  </TableRow>
                ))
              )}
            </TableBody>
          </Table>
        </div>
      </CardContent>
    </Card>
  );
}
