"use client";

import { type FormEvent, useEffect, useRef, useState } from "react";
import Link from "next/link";
import {
  AlertCircleIcon,
  CircleCheckIcon,
  CircleDotIcon,
  CircleIcon,
  FileTextIcon,
  ListChecksIcon,
  ListTodoIcon,
  TriangleAlertIcon,
  UploadIcon,
  XIcon,
} from "lucide-react";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import {
  Attachment,
  AttachmentAction,
  AttachmentActions,
  AttachmentContent,
  AttachmentDescription,
  AttachmentMedia,
  AttachmentTitle,
} from "@/components/ui/attachment";
import { Badge } from "@/components/ui/badge";
import { Button, buttonVariants } from "@/components/ui/button";
import {
  Card,
  CardAction,
  CardContent,
  CardDescription,
  CardFooter,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import { Field, FieldGroup } from "@/components/ui/field";
import { Input } from "@/components/ui/input";
import { useSession } from "@/components/app-shell";
import {
  Popover,
  PopoverContent,
  PopoverHeader,
  PopoverTitle,
  PopoverTrigger,
} from "@/components/ui/popover";
import { Spinner } from "@/components/ui/spinner";
import { toast } from "@/components/ui/toast";
import {
  Trace,
  TraceCollapsible,
  TraceCollapsibleContent,
  TraceCollapsibleTrigger,
  TraceDescription,
  TraceIcon,
  TraceLine,
  TraceTitle,
} from "@/components/ui/trace";
import { cn } from "@/lib/utils";
import { isTerminal, type DocumentResponse, type DocumentStatus } from "@/lib/documents";

const STATUS_HINTS: Record<DocumentStatus, string> = {
  queued: "Waiting for the worker to claim it.",
  converting: "Reading the PDF text layer with markitdown.",
  converted: "Markdown ready — extraction continues in the same pass.",
  extracting: "Validating CVProfile and storing the candidate.",
  done: "Candidate stored.",
  needs_ocr:
    "Too little text in this PDF to extract a candidate — it is either a scan or an almost empty page. Re-upload a readable PDF.",
  failed: "Pipeline stopped on an error.",
};

const STATUS_TOASTS: Record<
  DocumentStatus,
  { title: string; type: "success" | "info" | "warning" | "error" | "loading" }
> = {
  queued: { title: "Upload queued", type: "info" },
  converting: { title: "Conversion started", type: "loading" },
  converted: { title: "Conversion finished", type: "success" },
  extracting: { title: "Extraction started", type: "loading" },
  done: { title: "Extraction finished — candidate stored", type: "success" },
  needs_ocr: { title: "Not enough text to process", type: "warning" },
  failed: { title: "Processing failed", type: "error" },
};

const WORKFLOW_STAGES = [
  {
    status: "queued",
    label: "Queued the document",
    detail: "waiting for worker",
  },
  {
    status: "converting",
    label: "Converting PDF to markdown",
    detail: "markitdown text layer",
  },
  {
    status: "converted",
    label: "Converted and backed up",
    detail: "markdown + .md backup",
  },
  {
    status: "extracting",
    label: "Extracting CVProfile",
    detail: "validating candidate",
  },
  {
    status: "done",
    label: "Stored the candidate",
    detail: "pipeline complete",
  },
] as const;

const ATTACHMENT_STATE_LABELS = {
  idle: "Ready to upload",
  uploading: "Uploading…",
  processing: "Processing…",
  error: "Upload failed",
  done: "Uploaded",
} as const;

type TraceEvent = { status: DocumentStatus; at: number };

const timeFormatter = new Intl.DateTimeFormat(undefined, {
  hour: "2-digit",
  minute: "2-digit",
  second: "2-digit",
});

export default function Home() {
  const canUpload = (useSession()?.permissions ?? []).includes("upload");
  const [files, setFiles] = useState<File[]>([]);
  const [doc, setDoc] = useState<DocumentResponse | null>(null);
  const [batch, setBatch] = useState<DocumentResponse[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [uploading, setUploading] = useState(false);
  const [health, setHealth] = useState<string | null>(null);
  const [dragging, setDragging] = useState(false);
  const [events, setEvents] = useState<TraceEvent[]>([]);
  const announcedRef = useRef<string | null>(null);
  const inputRef = useRef<HTMLInputElement | null>(null);
  const terminalEvent = events.find((entry) => entry.status === doc?.status);
  const workflowBusy = doc !== null && !isTerminal(doc.status);
  const busy = uploading || workflowBusy;
  const attachmentState: keyof typeof ATTACHMENT_STATE_LABELS =
    error || doc?.status === "needs_ocr" || doc?.status === "failed"
      ? "error"
      : uploading
        ? "uploading"
        : workflowBusy
          ? "processing"
          : doc?.status === "done"
            ? "done"
            : "idle";

  useEffect(() => {
    fetch("/api/health")
      .then((response) => response.json())
      .then((body) => setHealth((body as { status: string }).status.toLowerCase()))
      .catch(() => setHealth("unavailable"));
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    const id = localStorage.getItem("rhai:last-document");
    if (id) {
      fetch(`/api/documents/${encodeURIComponent(id)}`, { cache: "no-store", signal: controller.signal })
        .then((response) => (response.ok ? response.json() : null))
        .then((body) => {
          if (body && !controller.signal.aborted) setDoc(body as DocumentResponse);
        })
        .catch(() => {});
    }
    return () => controller.abort();
  }, []);

  useEffect(() => {
    if (!doc) {
      announcedRef.current = null;
      return;
    }

    const status = doc.status;
    const key = `${doc.id}:${status}`;
    if (announcedRef.current === key) return;
    announcedRef.current = key;

    setEvents((current) => [
      ...current.filter((entry) => entry.status !== status),
      { status, at: Date.now() },
    ]);

    const step = STATUS_TOASTS[status];
    toast.add({
      title: step.title,
      description: doc.error ?? STATUS_HINTS[status],
      type: step.type,
    });

    if (isTerminal(status)) {
      const timer = setTimeout(() => {
        // A failed/needs_ocr toast keeps the reason on screen; only the busy card is cleared.
        if (status === "done") toast.close();
        resetRun();
      }, 2000);
      return () => clearTimeout(timer);
    }
  }, [doc?.id, doc?.status]);

  useEffect(() => {
    if (!doc || isTerminal(doc.status)) return;

    const id = doc.id;
    const timer = setInterval(async () => {
      try {
        const response = await fetch(`/api/documents/${id}`, { cache: "no-store" });
        if (!response.ok) return;
        const next = (await response.json()) as DocumentResponse;
        setDoc((current) => (current?.id === id ? next : current));
      } catch {
        // Transient poll failures are fine; the next tick retries.
      }
    }, 1000);

    return () => clearInterval(timer);
  }, [doc?.id, doc?.status]);

  function acceptFiles(list: FileList | null) {
    if (!list?.length) return;
    const picked = Array.from(list);
    const pdfs = picked.filter(
      (candidate) =>
        candidate.type === "application/pdf" || candidate.name.toLowerCase().endsWith(".pdf"),
    );
    // The picker stays empty so the same file can be picked again after a removal.
    if (inputRef.current) inputRef.current.value = "";
    if (!pdfs.length) {
      setError("Only PDF files are supported.");
      return;
    }
    setError(
      pdfs.length === picked.length
        ? null
        : `${picked.length - pdfs.length} file(s) skipped: only PDFs are supported.`,
    );
    setFiles((current) => [...current, ...pdfs]);
  }

  function removeFile(index: number) {
    setFiles((current) => current.filter((_, position) => position !== index));
  }

  function stageStatus(key: string): "running" | "error" | "pending" | "done" {
    if (!doc) return "pending";
    // Real backend steps win over the coarse status: while OCR reads a scan the
    // status still says "converting", but `convert` is done and `ocr` is running.
    const step =
      doc.steps?.[key === "converted" ? "md_backup_saved" : key === "extracting" ? "extract" : key];
    if (key === "ocr") {
      if (step?.status === "done") return "done";
      if (step?.status === "failed") return "error";
      if (step?.status === "running") return "running";
      return doc.converter === "rapidocr" ? "done" : "pending";
    }
    if (doc.status === "done") return "done";
    if (doc.status === "needs_ocr") {
      if (key === "queued" || key === "converting") return "done";
      return key === "converted" ? "error" : "pending";
    }
    if (doc.status === "failed") {
      if (key === "queued") return "done";
      return key === "converting" ? "error" : "pending";
    }
    if (step?.status === "done" || step?.status === "skipped") return "done";
    const active = WORKFLOW_STAGES.findIndex((stage) => stage.status === doc.status);
    const mine = WORKFLOW_STAGES.findIndex((stage) => stage.status === key);
    if (mine < active) return "done";
    if (mine === active) return "running";
    return "pending";
  }

  function resetRun() {
    // Clear the chain, the document card and the picked file so the card is idle
    // and ready for the next CV, whatever the run ended on.
    setDoc(null);
    setBatch([]);
    setEvents([]);
    setError(null);
    setFiles([]);
    if (inputRef.current) inputRef.current.value = "";
    localStorage.removeItem("rhai:last-document");
  }

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!files.length) return;

    setUploading(true);
    setError(null);
    setDoc(null);
    setBatch([]);
    setEvents([]);

    const uploaded: DocumentResponse[] = [];
    try {
      // Sequential on purpose: the worker claims one document at a time anyway, and a single
      // failure names the file instead of losing the whole batch.
      for (const item of files) {
        const body = new FormData();
        body.append("file", item);
        const response = await fetch("/api/documents", { method: "POST", body });
        if (!response.ok) {
          const payload = (await response.json().catch(() => null)) as { detail?: string } | null;
          throw new Error(`${item.name}: ${payload?.detail ?? `upload failed (${response.status})`}`);
        }
        const result = (await response.json()) as DocumentResponse;
        uploaded.push(result);
        if (response.status === 200) {
          // 200 (not 202) means the SHA-256 was already stored; skip the status toast for it.
          // shortcut: DocumentResponse has no archived flag, so a re-uploaded archived CV just
          // reads as "already in the corpus" — add the field if RH needs a separate warning.
          announcedRef.current = `${result.id}:${result.status}`;
          toast.add({
            title: "Already uploaded",
            description: `"${item.name}" is already in the corpus (${result.status}).`,
            type: "warning",
          });
        }
      }
      setBatch(uploaded);
      // Follow the first document the worker still has to process; fall back to the first one.
      const tracked = uploaded.find((entry) => !isTerminal(entry.status)) ?? uploaded[0];
      if (tracked) {
        localStorage.setItem("rhai:last-document", tracked.id);
        setDoc(tracked);
      }
    } catch (cause) {
      setBatch(uploaded);
      if (uploaded.length) setDoc(uploaded[0]);
      setError(cause instanceof Error ? cause.message : "Upload failed");
    } finally {
      setUploading(false);
    }
  }

  // Queue (shadcn AI Elements): stages split into what is left and what is done.
  // The OCR item only appears when OCR actually ran (step present or converter).
  const showOcr = Boolean(doc?.steps?.ocr || doc?.converter === "rapidocr");
  const ocrChars = doc?.steps?.ocr?.chars;
  const stageDefs = [
    WORKFLOW_STAGES[0],
    WORKFLOW_STAGES[1],
    ...(showOcr
      ? [
          {
            status: "ocr",
            label: "Recovering text with OCR",
            detail: ocrChars ? `${ocrChars} chars recovered` : "local RapidOCR",
          },
        ]
      : []),
    WORKFLOW_STAGES[2],
    WORKFLOW_STAGES[3],
    WORKFLOW_STAGES[4],
  ];
  const queueStages = stageDefs.map((stage, index) => {
    const stepAt = doc?.steps?.[
      stage.status === "converted"
        ? "md_backup_saved"
        : stage.status === "extracting"
          ? "extract"
          : stage.status
    ]?.at;
    const parsed = stepAt ? Date.parse(stepAt) : NaN;
    const event = events.find((entry) => entry.status === stage.status);
    return {
      key: stage.status,
      label: stage.label,
      detail: stage.detail,
      state: stageStatus(stage.status),
      at: Number.isNaN(parsed) ? event?.at : parsed,
      index,
      total: stageDefs.length,
    };
  });
  const toDoStages = queueStages.filter((stage) => stage.state !== "done");
  const completedStages = queueStages.filter((stage) => stage.state === "done");

  function queueItem(stage: (typeof queueStages)[number]) {
    const ItemIcon =
      stage.state === "done"
        ? CircleCheckIcon
        : stage.state === "running"
          ? CircleDotIcon
          : stage.state === "error"
            ? TriangleAlertIcon
            : CircleIcon;
    return (
      <TraceLine key={stage.key} status={stage.state}>
        <TraceIcon>
          <ItemIcon />
        </TraceIcon>
        <TraceTitle>{stage.label}</TraceTitle>
        <TraceDescription
          className={
            stage.state === "done" ? "text-green-600/70 dark:text-green-400/70" : undefined
          }
        >
          {stage.index + 1}/{stage.total} ·{" "}
          {(stage.at !== undefined || stage.state === "done") &&
            `${stage.at !== undefined ? timeFormatter.format(stage.at) : "done"} · `}
          {stage.detail}
        </TraceDescription>
      </TraceLine>
    );
  }

  return (
    <div className="mx-auto grid w-full max-w-5xl grid-cols-1 gap-8 px-6 py-16 md:grid-cols-2">
      <div className="col-span-full flex flex-col gap-2">
        <h1 className="text-2xl font-semibold tracking-tight">CV ingestion</h1>
        <p className="text-sm text-muted-foreground">
          Upload one or more PDFs. Their status follows the backend worker automatically.
        </p>
        <p className="flex items-center gap-2 text-xs text-muted-foreground">
          Backend health:
          <Badge
            aria-live="polite"
            variant={health === "ok" ? "default" : "secondary"}
            className={health === "ok" ? "bg-green-100 text-green-700" : undefined}
          >
            {health ?? "checking…"}
          </Badge>
        </p>
      </div>

      {canUpload ? (
      <Card className="min-w-0">
        <form onSubmit={submit}>
          <CardHeader>
            <CardTitle>Upload a CV</CardTitle>
            <CardDescription>PDF files only.</CardDescription>
          </CardHeader>
          <CardContent>
            <FieldGroup className="mt-2">
              <Field data-disabled={busy} className="gap-4">
                <Input
                  ref={inputRef}
                  id="file"
                  type="file"
                  multiple
                  accept="application/pdf,.pdf"
                  className="sr-only"
                  disabled={busy}
                  onChange={(event) => acceptFiles(event.target.files)}
                />
                <label
                  htmlFor="file"
                  aria-disabled={busy}
                  className={cn(
                    "flex cursor-pointer flex-col items-center justify-center gap-2 rounded-xl border border-dashed px-6 py-10 text-center transition-colors",
                    dragging ? "border-primary bg-primary/5" : "border-border bg-muted/30",
                    busy && "cursor-not-allowed opacity-60",
                  )}
                  onDragOver={(event) => {
                    event.preventDefault();
                    if (!busy) setDragging(true);
                  }}
                  onDragLeave={() => setDragging(false)}
                  onDrop={(event) => {
                    event.preventDefault();
                    setDragging(false);
                    if (busy) return;
                    acceptFiles(event.dataTransfer.files);
                  }}
                >
                  <UploadIcon />
                  <span className="text-sm font-medium">
                    {dragging ? "Drop the PDFs here" : "Drop PDFs here or click to browse"}
                  </span>
                  <span className="text-xs text-muted-foreground">PDF only · up to 10 MB each</span>
                </label>
                {files.map((item, index) => (
                  <Attachment
                    key={`${item.name}-${item.size}-${index}`}
                    state={attachmentState}
                    size="sm"
                  >
                    <AttachmentMedia>
                      <FileTextIcon />
                    </AttachmentMedia>
                    <AttachmentContent>
                      <AttachmentTitle>{item.name}</AttachmentTitle>
                      <AttachmentDescription>
                        PDF · {Math.max(1, Math.ceil(item.size / 1024))} KB
                        {files.length === 1
                          ? ` · ${ATTACHMENT_STATE_LABELS[attachmentState]}`
                          : ""}
                      </AttachmentDescription>
                    </AttachmentContent>
                    <AttachmentActions>
                      <AttachmentAction
                        aria-label={`Remove ${item.name}`}
                        disabled={busy}
                        onClick={() => removeFile(index)}
                      >
                        <XIcon />
                      </AttachmentAction>
                    </AttachmentActions>
                  </Attachment>
                ))}
              </Field>
            </FieldGroup>
          </CardContent>
          <CardFooter className="mt-(--card-spacing) mb-(--card-spacing) justify-end">
            <Button type="submit" disabled={!files.length || busy}>
              {(uploading || workflowBusy) && <Spinner data-icon="inline-start" />}
              {uploading
                ? `Uploading ${files.length}…`
                : workflowBusy
                  ? "Processing…"
                  : files.length > 1
                    ? `Upload ${files.length} PDFs`
                    : "Upload PDF"}
            </Button>
          </CardFooter>
        </form>
      </Card>
      ) : (
        <Card className="min-w-0">
          <CardHeader>
            <CardTitle>Upload not allowed</CardTitle>
            <CardDescription>Your account does not have the upload permission.</CardDescription>
          </CardHeader>
        </Card>
      )}

      <Card className="min-w-0">
        <CardHeader>
          <CardTitle>Workflow</CardTitle>
          <CardAction className="flex items-center gap-2">
            <Badge variant="outline">{workflowBusy ? "live" : "idle"}</Badge>
            <Popover>
              <PopoverTrigger render={<Button variant="ghost" size="xs" />}>
                Info
              </PopoverTrigger>
              <PopoverContent align="end" className="w-80">
                <PopoverHeader>
                  <PopoverTitle>Status guide</PopoverTitle>
                </PopoverHeader>
                <ul className="flex flex-col gap-1">
                  {Object.entries(STATUS_HINTS).map(([status, hint]) => (
                    <li key={status}>
                      <span className="font-mono">{status}</span> — {hint}
                    </li>
                  ))}
                </ul>
                <p className="text-muted-foreground">
                  Converted documents are finished in the same worker pass. The backfill script only
                  handles leftovers.
                </p>
              </PopoverContent>
            </Popover>
          </CardAction>
        </CardHeader>
        <CardContent>
          <Trace aria-live="polite">
            {toDoStages.length > 0 && (
              <TraceCollapsible defaultOpen>
                <TraceCollapsibleTrigger>
                  <TraceLine>
                    <TraceIcon>
                      <ListTodoIcon />
                    </TraceIcon>
                    <TraceTitle>{toDoStages.length} to do</TraceTitle>
                  </TraceLine>
                </TraceCollapsibleTrigger>
                <TraceCollapsibleContent>
                  <Trace>{toDoStages.map(queueItem)}</Trace>
                </TraceCollapsibleContent>
              </TraceCollapsible>
            )}
            {completedStages.length > 0 && (
              <TraceCollapsible defaultOpen>
                <TraceCollapsibleTrigger>
                  <TraceLine>
                    <TraceIcon>
                      <ListChecksIcon />
                    </TraceIcon>
                    <TraceTitle>{completedStages.length} completed</TraceTitle>
                  </TraceLine>
                </TraceCollapsibleTrigger>
                <TraceCollapsibleContent>
                  <Trace>
                    {completedStages.map(queueItem)}
                    {doc?.status === "done" && (
                      <TraceLine status="done">
                        <TraceIcon>
                          <CircleCheckIcon />
                        </TraceIcon>
                        <TraceTitle>AI tokens used</TraceTitle>
                        <TraceDescription>{doc.tokens_used} tokens</TraceDescription>
                      </TraceLine>
                    )}
                  </Trace>
                </TraceCollapsibleContent>
              </TraceCollapsible>
            )}
            {doc && (doc.status === "needs_ocr" || doc.status === "failed") && (
              <TraceCollapsible defaultOpen>
                <TraceCollapsibleTrigger>
                  <TraceLine status="error">
                    <TraceIcon>
                      <TriangleAlertIcon />
                    </TraceIcon>
                    <TraceTitle>
                      {doc.status === "needs_ocr"
                        ? "Stopped: not enough text in the PDF"
                        : "Pipeline failed"}
                    </TraceTitle>
                    <TraceDescription>
                      {terminalEvent ? timeFormatter.format(terminalEvent.at) : "pending"} · terminal
                    </TraceDescription>
                  </TraceLine>
                </TraceCollapsibleTrigger>
                <TraceCollapsibleContent>
                  {doc.error ?? STATUS_HINTS[doc.status]}
                </TraceCollapsibleContent>
              </TraceCollapsible>
            )}
          </Trace>
        </CardContent>
      </Card>

      {error && (
        <Alert variant="destructive" className="col-span-full">
          <AlertCircleIcon />
          <AlertTitle>Upload problem</AlertTitle>
          <AlertDescription>{error}</AlertDescription>
        </Alert>
      )}

      {doc && (
        <Card size="sm" className="col-span-full" aria-live="polite">
          <CardHeader>
            <CardTitle>Document</CardTitle>
          </CardHeader>
          <CardContent className="flex flex-col gap-3 text-sm">
            <div className="flex justify-between gap-4">
              <span className="text-muted-foreground">ID</span>
              <span className="break-all font-mono text-xs">{doc.id}</span>
            </div>
            <div className="flex justify-between gap-4">
              <span className="text-muted-foreground">Status</span>
              <span className="font-medium">{doc.status}</span>
            </div>
            <div className="flex justify-between gap-4">
              <span className="text-muted-foreground">AI tokens used</span>
              <span className="font-medium">{doc.tokens_used ?? 0}</span>
            </div>
            {doc.original_filename && (
              <div className="flex justify-between gap-4">
                <span className="text-muted-foreground">File</span>
                <span className="break-all text-right">{doc.original_filename}</span>
              </div>
            )}
            {doc.error && (
              <div className="flex justify-between gap-4">
                <span className="text-muted-foreground">Error</span>
                <span className="text-right text-destructive">{doc.error}</span>
              </div>
            )}
          </CardContent>
        </Card>
      )}
      {batch.length > 1 && (
        <Card size="sm" className="col-span-full" aria-live="polite">
          <CardHeader>
            <CardTitle>Uploaded in this run</CardTitle>
            <CardAction>
              <Link
                href="/documents"
                className={buttonVariants({ variant: "outline", size: "xs" })}
              >
                All documents
              </Link>
            </CardAction>
          </CardHeader>
          <CardContent className="flex flex-col gap-2 text-sm">
            {batch.map((entry) => (
              <span key={entry.id} className="truncate">
                {entry.original_filename ?? entry.id}
              </span>
            ))}
            <span className="text-xs text-muted-foreground">
              The workflow above follows the first one; every status is in Documents.
            </span>
          </CardContent>
        </Card>
      )}
    </div>
  );
}
