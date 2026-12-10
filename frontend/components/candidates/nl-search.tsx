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
import { toast } from "@/components/ui/toast";
import { useLanguage } from "@/lib/i18n";
import type { CandidateFilters, CandidateListItem } from "@/lib/candidates";
import { CandidatesTable } from "./candidates-table";
import { PromptInput } from "./prompt-input";
import { SearchSuggestions } from "./search-suggestions";

type ChatMessage = { role: "user" | "assistant"; content: string };

const GREETING =
  "Describe the candidate you need. I'll search the database and summarize the results.";

interface SearchResponse {
  reply: string;
  filters: CandidateFilters;
  candidates: CandidateListItem[];
  summary: string;
  total: number;
}

// A chat that searches the database: every turn runs the search, summarizes results, and shows them.
export function NLSearch() {
  const router = useRouter();
  const session = useSession();
  const { t } = useLanguage();
  const canSearch = (session?.permissions ?? []).includes("ai_search");
  const [draft, setDraft] = useState("");
  const [messages, setMessages] = useState<ChatMessage[]>([]);

  function handleSuggestion(prompt: string, filters?: CandidateFilters) {
    setDraft(prompt);
    if (filters) setFilters(filters);
    // Auto-submit after a tick so the form picks up the draft
    setTimeout(() => {
      const form = document.querySelector('form[aria-label="Search prompt"]')?.closest("form");
      form?.requestSubmit();
    }, 0);
  }
  const [filters, setFilters] = useState<CandidateFilters | null>(null);
  const [candidates, setCandidates] = useState<CandidateListItem[]>([]);
  const [summary, setSummary] = useState<string | null>(null);
  const [total, setTotal] = useState<number | null>(null);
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
      setMessages([...thread, { role: "assistant", content: reply || "Search completed." }]);
      const next = (data.filters ?? {}) as CandidateFilters;
      setFilters(Object.keys(next).length ? next : null);
      setCandidates(data.candidates ?? []);
      setSummary(data.summary ?? null);
      setTotal(data.total ?? null);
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
                  Searching…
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

        {summary && !busy && !error && (
          <Message>
            <MessageAvatar className="size-8 rounded-full bg-primary text-primary-foreground">
              <SparklesIcon className="size-4" />
            </MessageAvatar>
            <MessageContent>
              <MessageHeader>Summary</MessageHeader>
              <Bubble variant="secondary">
                <BubbleContent className="whitespace-pre-wrap text-sm">{summary}</BubbleContent>
              </Bubble>
            </MessageContent>
          </Message>
        )}

        {messages.length === 0 && !busy && !error && (
          <Message>
            <MessageContent>
              <SearchSuggestions onSelect={handleSuggestion} disabled={busy} />
            </MessageContent>
          </Message>
        )}
      </MessageGroup>

      <PromptInput
        value={draft}
        onChange={setDraft}
        onSubmit={send}
        busy={busy}
        placeholder="e.g. QA engineers in Casablanca with ISTQB and Python, rated 7 or more"
      />

      {(filters || candidates.length > 0) && (
        <div className="flex flex-wrap items-start gap-3">
          {filters && (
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
          )}
          {total != null && (
            <Badge variant="outline" aria-live="polite">
              {total} matching total
            </Badge>
          )}
        </div>
      )}

      {candidates.length > 0 && (
        <div className="border-t pt-4">
          <h3 className="text-sm font-medium mb-3">
            Results ({candidates.length} shown, {total ?? "?"} total)
          </h3>
          <CandidatesTable
            initialCandidates={candidates}
            initialTotal={total ?? candidates.length}
            filters={filters ?? undefined}
            onFavoriteChange={(documentId, favorite) => {
              const candidate = candidates.find((c) => c.document_id === documentId);
              const name = candidate?.full_name ?? "Candidate";
              toast.add({
                title: favorite ? t("addedToFavorites") : t("removedFromFavorites"),
                description: name,
                type: "success",
              });
            }}
          />
        </div>
      )}
    </div>
  );
}