"use client";

import { type FormEvent, useEffect, useRef, useState } from "react";
import {
  AlertCircleIcon,
  BrainCircuitIcon,
  BrainIcon,
  CircleCheckIcon,
  ClockIcon,
  FileSearchIcon,
  FileTextIcon,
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
import { Button } from "@/components/ui/button";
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
  needs_ocr: "No text layer found — extraction cannot run.",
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
  needs_ocr: { title: "OCR required", type: "warning" },
  failed: { title: "Processing failed", type: "error" },
};

const WORKFLOW_STAGES = [
  {
    status: "queued",
    label: "Queued the document",
    detail: "waiting for worker",
    Icon: ClockIcon,
  },
  {
    status: "converting",
    label: "Converting PDF to markdown",
    detail: "markitdown text layer",
    Icon: FileSearchIcon,
  },
  {
    status: "converted",
    label: "Converted and backed up",
    detail: "markdown + .md backup",
    Icon: FileTextIcon,
  },
  {
    status: "extracting",
    label: "Extracting CVProfile",
    detail: "validating candidate",
    Icon: BrainIcon,
  },
  {
    status: "done",
    label: "Stored the candidate",
    detail: "pipeline complete",
    Icon: CircleCheckIcon,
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
  const [file, setFile] = useState<File | null>(null);
  const [doc, setDoc] = useState<DocumentResponse | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [uploading, setUploading] = useState(false);
  const [health, setHealth] = useState<string | null>(null);
  const [dragging, setDragging] = useState(false);
  const [events, setEvents] = useState<TraceEvent[]>([]);
  const announcedRef = useRef<string | null>(null);
  const inputRef = useRef<HTMLInputElement | null>(null);
  const activeIndex = doc ? WORKFLOW_STAGES.findIndex((stage) => stage.status === doc.status) : -1;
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

    if (status === "done") {
      const timer = setTimeout(() => {
        toast.close();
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

  function acceptFile(candidate: File | undefined) {
    if (!candidate) return;
    if (
      candidate.type !== "application/pdf" &&
      !candidate.name.toLowerCase().endsWith(".pdf")
    ) {
      setError("Only PDF files are supported.");
      setFile(null);
      return;
    }
    setError(null);
    setFile(candidate);
  }

  function stageStatus(index: number): "running" | "error" | "pending" | "done" {
    if (!doc) return "pending";
    if (doc.status === "done") return "done";
    if (doc.status === "needs_ocr") {
      if (index < 2) return "done";
      return index === 2 ? "error" : "pending";
    }
    if (doc.status === "failed") {
      if (index === 0) return "done";
      return index === 1 ? "error" : "pending";
    }
    if (index < activeIndex) return "done";
    if (index === activeIndex) return "running";
    return "pending";
  }

  function resetRun() {
    // Every step passed OK — clear the chain, the document card and the picked file
    // so the card is idle and ready for the next CV.
    setDoc(null);
    setEvents([]);
    setError(null);
    setFile(null);
    if (inputRef.current) inputRef.current.value = "";
    localStorage.removeItem("rhai:last-document");
  }

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!file) return;

    setUploading(true);
    setError(null);
    setDoc(null);
    setEvents([]);

    try {
      const body = new FormData();
      body.append("file", file);
      const response = await fetch("/api/documents", { method: "POST", body });
      if (!response.ok) {
        const payload = (await response.json().catch(() => null)) as { detail?: string } | null;
        throw new Error(payload?.detail ?? `Upload failed (${response.status})`);
      }
      const uploaded = (await response.json()) as DocumentResponse;
      if (response.status === 200) {
        // 200 (not 202) means the SHA-256 was already stored; skip the status toast for it.
        // shortcut: DocumentResponse has no archived flag, so a re-uploaded archived CV just reads
        // as "already in the corpus" — add the field if RH needs a separate warning.
        announcedRef.current = `${uploaded.id}:${uploaded.status}`;
        toast.add({
          title: "Already uploaded",
          description: `"${file.name}" is already in the corpus (${uploaded.status}).`,
          type: "warning",
        });
      }
      localStorage.setItem("rhai:last-document", uploaded.id);
      setDoc(uploaded);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Upload failed");
    } finally {
      setUploading(false);
    }
  }

  return (
    <div className="mx-auto grid w-full max-w-5xl grid-cols-1 gap-8 px-6 py-16 md:grid-cols-2">
      <div className="col-span-full flex flex-col gap-2">
        <h1 className="text-2xl font-semibold tracking-tight">CV ingestion</h1>
        <p className="text-sm text-muted-foreground">
          Upload a PDF. Its status follows the backend worker automatically.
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
                  accept="application/pdf,.pdf"
                  className="sr-only"
                  disabled={busy}
                  onChange={(event) => acceptFile(event.target.files?.[0])}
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
                    acceptFile(event.dataTransfer.files[0]);
                  }}
                >
                  <UploadIcon />
                  <span className="text-sm font-medium">
                    {dragging ? "Drop the PDF here" : "Drop a PDF here or click to browse"}
                  </span>
                  <span className="text-xs text-muted-foreground">PDF only · up to 10 MB</span>
                </label>
                {file && (
                  <Attachment state={attachmentState} size="sm">
                    <AttachmentMedia>
                      <FileTextIcon />
                    </AttachmentMedia>
                    <AttachmentContent>
                      <AttachmentTitle>{file.name}</AttachmentTitle>
                      <AttachmentDescription>
                        PDF · {Math.max(1, Math.ceil(file.size / 1024))} KB ·{" "}
                        {ATTACHMENT_STATE_LABELS[attachmentState]}
                      </AttachmentDescription>
                    </AttachmentContent>
                    <AttachmentActions>
                      <AttachmentAction
                        aria-label={`Remove ${file.name}`}
                        disabled={busy}
                        onClick={() => {
                          setFile(null);
                          if (inputRef.current) inputRef.current.value = "";
                        }}
                      >
                        <XIcon />
                      </AttachmentAction>
                    </AttachmentActions>
                  </Attachment>
                )}
              </Field>
            </FieldGroup>
          </CardContent>
          <CardFooter className="mt-(--card-spacing) mb-(--card-spacing) justify-end">
            <Button type="submit" disabled={!file || busy}>
              {(uploading || workflowBusy) && <Spinner data-icon="inline-start" />}
              {uploading ? "Uploading…" : workflowBusy ? "Processing…" : "Upload PDF"}
            </Button>
          </CardFooter>
        </form>
      </Card>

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
            {WORKFLOW_STAGES.map((stage, index) => {
              const Icon = stage.Icon;
              const status = stageStatus(index);
              const event = events.find((entry) => entry.status === stage.status);
              return (
                <TraceLine key={stage.status} status={status}>
                  <TraceIcon>
                    <Icon />
                  </TraceIcon>
                  <TraceTitle>{stage.label}</TraceTitle>
                  <TraceDescription
                    className={
                      status === "done" ? "text-green-600/70 dark:text-green-400/70" : undefined
                    }
                  >
                    {index + 1}/{WORKFLOW_STAGES.length} ·{" "}
                    {event ? timeFormatter.format(event.at) : status === "done" ? "done" : "pending"} ·{" "}
                    {stage.detail}
                  </TraceDescription>
                  {status === "done" && <CircleCheckIcon aria-hidden="true" className="size-3.5 shrink-0" />}
                </TraceLine>
              );
            })}
            {doc?.status === "done" && (
              <TraceLine status="done">
                <TraceIcon>
                  <BrainCircuitIcon />
                </TraceIcon>
                <TraceTitle>AI tokens used</TraceTitle>
                <TraceDescription>{doc.tokens_used} tokens</TraceDescription>
                <CircleCheckIcon aria-hidden="true" className="size-3.5 shrink-0" />
              </TraceLine>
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
                        ? "Stopped: PDF has no text layer"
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
          <AlertTitle>Upload failed</AlertTitle>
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
    </div>
  );
}
