"use client";

import { type FormEvent, useState } from "react";
import { SearchIcon, SparklesIcon, Trash2Icon } from "lucide-react";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import { Field, FieldGroup, FieldLabel } from "@/components/ui/field";
import { Input } from "@/components/ui/input";
import { Spinner } from "@/components/ui/spinner";
import { Textarea } from "@/components/ui/textarea";
import { draftToFilters, type CandidateFilters } from "@/lib/candidates";
import { CandidatesTable } from "./candidates-table";

// One sentence in, editable filters out: the query only runs once the user presses Search.
export function NLSearch() {
  const [query, setQuery] = useState("");
  const [draft, setDraft] = useState<Record<string, string> | null>(null);
  const [applied, setApplied] = useState<CandidateFilters | null>(null);
  const [matched, setMatched] = useState<number | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function parse(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setBusy(true);
    setError(null);
    setApplied(null);
    setMatched(null);
    try {
      const response = await fetch("/api/candidates/parse-filters", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ query }),
        cache: "no-store",
      });
      const data = await response.json();
      if (!response.ok) {
        throw new Error(
          typeof data.detail === "string" ? data.detail : "the request could not be parsed",
        );
      }
      const values: Record<string, string> = {};
      for (const [key, value] of Object.entries(data.filters as Record<string, unknown>)) {
        values[key] = Array.isArray(value) ? value.join(", ") : String(value);
      }
      setDraft(values);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "the request could not be parsed");
      setDraft(null);
    } finally {
      setBusy(false);
    }
  }

  function update(key: string, value: string) {
    if (!draft) return;
    setDraft({ ...draft, [key]: value });
  }

  function remove(key: string) {
    if (!draft) return;
    const next = { ...draft };
    delete next[key];
    setDraft(next);
  }

  const entries = draft ? Object.entries(draft) : [];

  return (
    <div className="flex w-full flex-col gap-4 px-6 pt-4 pb-10">
      <Card>
        <form onSubmit={parse}>
          <CardHeader>
            <CardTitle className="flex flex-wrap items-center gap-2">
              <SparklesIcon />
              Ask for candidates
              {matched != null ? (
                <Badge variant="outline" aria-live="polite">
                  {matched} matching
                </Badge>
              ) : null}
            </CardTitle>
            <CardDescription>
              Describe who you are looking for. The filters come back editable — nothing is
              searched until you press Search.
            </CardDescription>
          </CardHeader>
          <CardContent className="flex flex-col gap-3">
            <Textarea
              value={query}
              onChange={(event) => setQuery(event.target.value)}
              rows={3}
              placeholder="e.g. QA engineers in Casablanca with ISTQB and Python, rated 7 or more"
              aria-label="Candidate request"
            />
            <div>
              <Button type="submit" disabled={busy || !query.trim()}>
                {busy ? <Spinner /> : <SparklesIcon />}
                Parse
              </Button>
            </div>
          </CardContent>
        </form>
      </Card>

      {error ? (
        <Alert variant="destructive">
          <AlertTitle>Could not parse the request</AlertTitle>
          <AlertDescription>{error}</AlertDescription>
        </Alert>
      ) : null}

      {draft ? (
        entries.length ? (
          <Card>
            <CardHeader>
              <CardTitle>Filters from your sentence</CardTitle>
              <CardDescription>
                Edit or remove any value before searching. Every field narrows the result.
              </CardDescription>
            </CardHeader>
            <CardContent className="flex flex-col gap-4">
              <FieldGroup className="grid gap-3 sm:grid-cols-2">
                {entries.map(([key, value]) => (
                  <Field key={key}>
                    <FieldLabel htmlFor={`nl-${key}`}>{key.replaceAll("_", " ")}</FieldLabel>
                    <div className="flex items-center gap-2">
                      <Input
                        id={`nl-${key}`}
                        value={value}
                        onChange={(event) => update(key, event.target.value)}
                      />
                      <Button
                        type="button"
                        variant="ghost"
                        size="icon"
                        aria-label={`Remove ${key}`}
                        onClick={() => remove(key)}
                      >
                        <Trash2Icon />
                      </Button>
                    </div>
                  </Field>
                ))}
              </FieldGroup>
              <div>
                <Button type="button" onClick={() => setApplied(draftToFilters(draft))}>
                  <SearchIcon />
                  Search
                </Button>
              </div>
            </CardContent>
          </Card>
        ) : (
          <Card>
            <CardContent className="pt-6 text-sm text-muted-foreground">
              No filter recognised. Rephrase the request with a city, a skill, a role or a score.
            </CardContent>
          </Card>
        )
      ) : null}

      {applied ? <CandidatesTable filters={applied} onTotal={setMatched} /> : null}
    </div>
  );
}
