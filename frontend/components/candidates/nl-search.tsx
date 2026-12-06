"use client";

import { type FormEvent, useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { SparklesIcon } from "lucide-react";
import { useSession } from "@/components/app-shell";
import { Badge } from "@/components/ui/badge";
import { Bubble, BubbleContent } from "@/components/ui/bubble";
import { Button } from "@/components/ui/button";
import {
  Message,
  MessageAvatar,
  MessageContent,
  MessageGroup,
  MessageHeader,
} from "@/components/ui/message";
import { Spinner } from "@/components/ui/spinner";
import { Textarea } from "@/components/ui/textarea";
import type { CandidateFilters } from "@/lib/candidates";
import { CandidatesTable } from "./candidates-table";

type ChatMessage = { role: "user" | "assistant"; content: string };

const GREETING =
  "Describe the candidate you need, then refine it: “only Rabat”, “rated 7 or more”, " +
  "“actually, drop the rating”.";

// A chat that maintains a search: every reply carries the full filter set, and the table reruns.
export function NLSearch() {
  const router = useRouter();
  const session = useSession();
  const canSearch = (session?.permissions ?? []).includes("ai_search");
  const [draft, setDraft] = useState("");
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [filters, setFilters] = useState<CandidateFilters | null>(null);
  const [matched, setMatched] = useState<number | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!canSearch) router.replace("/dashboard");
  }, [canSearch, router]);

  async function send(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const text = draft.trim();
    if (!text || busy) return;
    const thread: ChatMessage[] = [...messages, { role: "user", content: text }];
    setMessages(thread);
    setDraft("");
    setBusy(true);
    setError(null);
    try {
      const response = await fetch("/api/candidates/chat", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ messages: thread.slice(-20), filters: filters ?? {} }),
        cache: "no-store",
      });
      const data = await response.json();
      if (!response.ok) {
        throw new Error(
          typeof data.detail === "string" ? data.detail : "the assistant is unavailable",
        );
      }
      const reply = typeof data.reply === "string" ? data.reply.trim() : "";
      setMessages([...thread, { role: "assistant", content: reply || "Search updated." }]);
      const next = (data.filters ?? {}) as CandidateFilters;
      setMatched(null);
      setFilters(Object.keys(next).length ? next : null);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "the assistant is unavailable");
    } finally {
      setBusy(false);
    }
  }

  if (!session || !canSearch) {
    return (
      <div className="px-6 pt-4 text-sm text-muted-foreground">No access. Redirecting.</div>
    );
  }

  return (
    <div className="flex w-full flex-col gap-6 px-6 pt-4 pb-10">
      <MessageGroup className="gap-6">
        <Message>
          <MessageAvatar className="size-8 rounded-full bg-primary text-primary-foreground">
            <SparklesIcon className="size-4" />
          </MessageAvatar>
          <MessageContent>
            <MessageHeader>AI search</MessageHeader>
            <Bubble variant="secondary">
              <BubbleContent>{GREETING}</BubbleContent>
            </Bubble>
          </MessageContent>
        </Message>

        {messages.map((message, index) =>
          message.role === "user" ? (
            <Message key={index} align="end">
              <MessageContent>
                <Bubble>
                  <BubbleContent>{message.content}</BubbleContent>
                </Bubble>
              </MessageContent>
            </Message>
          ) : (
            <Message key={index}>
              <MessageAvatar className="size-8 rounded-full bg-primary text-primary-foreground">
                <SparklesIcon className="size-4" />
              </MessageAvatar>
              <MessageContent>
                <MessageHeader>AI search</MessageHeader>
                <Bubble variant="secondary">
                  <BubbleContent>{message.content}</BubbleContent>
                </Bubble>
              </MessageContent>
            </Message>
          ),
        )}

        {busy ? (
          <Message>
            <MessageAvatar className="size-8 rounded-full bg-primary text-primary-foreground">
              <SparklesIcon className="size-4" />
            </MessageAvatar>
            <MessageContent>
              <Bubble variant="ghost" role="status">
                <BubbleContent className="flex items-center gap-2 text-muted-foreground">
                  <Spinner />
                  Thinking…
                </BubbleContent>
              </Bubble>
            </MessageContent>
          </Message>
        ) : null}

        {error ? (
          <Message>
            <MessageAvatar className="size-8 rounded-full bg-primary text-primary-foreground">
              <SparklesIcon className="size-4" />
            </MessageAvatar>
            <MessageContent>
              <Bubble variant="destructive">
                <BubbleContent>{error}</BubbleContent>
              </Bubble>
            </MessageContent>
          </Message>
        ) : null}
      </MessageGroup>

      <form onSubmit={send} className="flex flex-col gap-3">
        <Textarea
          value={draft}
          onChange={(event) => setDraft(event.target.value)}
          onKeyDown={(event) => {
            if (event.key === "Enter" && !event.shiftKey) {
              event.preventDefault();
              if (draft.trim()) event.currentTarget.form?.requestSubmit();
            }
          }}
          rows={3}
          placeholder="e.g. QA engineers in Casablanca with ISTQB and Python, rated 7 or more"
          aria-label="Message"
        />
        <div className="flex items-center justify-between gap-2">
          <p className="text-xs text-muted-foreground">
            Enter to send, Shift+Enter for a new line.
          </p>
          <Button type="submit" disabled={busy || !draft.trim()}>
            {busy ? <Spinner /> : <SparklesIcon />}
            Send
          </Button>
        </div>
      </form>

      {filters ? (
        <div className="flex flex-wrap items-start gap-3">
          <details className="text-xs">
            <summary className="cursor-pointer text-muted-foreground select-none">
              Filters · {Object.keys(filters).length}
            </summary>
            <ul className="mt-2 flex flex-wrap gap-1.5">
              {Object.entries(filters).map(([key, value]) => (
                <li key={key}>
                  <Badge variant="outline">
                    {key.replaceAll("_", " ")}:{" "}
                    {Array.isArray(value) ? value.join(", ") : String(value)}
                  </Badge>
                </li>
              ))}
            </ul>
          </details>
          {matched != null ? (
            <Badge variant="outline" aria-live="polite">
              {matched} matching
            </Badge>
          ) : null}
        </div>
      ) : null}

      {filters ? <CandidatesTable filters={filters} onTotal={setMatched} /> : null}
    </div>
  );
}
