"use client";

import { useState, type FormEvent } from "react";
import { FilterIcon, RotateCcwIcon, SearchIcon } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import { Field, FieldLabel } from "@/components/ui/field";
import { Input } from "@/components/ui/input";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import type { CandidateFilters } from "@/lib/candidates";
import { CandidatesTable } from "./candidates-table";

type FieldDef = {
  key: keyof CandidateFilters;
  label: string;
  placeholder?: string;
  type?: "number" | "date";
};

// One tab per group; mirrors the query params GET /candidates accepts.
// The free-text box lives in the table below and ANDs with these.
const GROUPS: { id: string; title: string; fields: FieldDef[] }[] = [
  {
    id: "identity",
    title: "Identity",
    fields: [
      { key: "name", label: "Full name", placeholder: "Ada" },
      { key: "email", label: "Email contains", placeholder: "@company.com" },
      { key: "phone", label: "Phone contains", placeholder: "0600" },
    ],
  },
  {
    id: "location",
    title: "Location",
    fields: [
      { key: "city", label: "City", placeholder: "Casablanca" },
      { key: "country", label: "Country", placeholder: "Morocco" },
    ],
  },
  {
    id: "experience",
    title: "Skills & roles",
    fields: [
      { key: "skills", label: "Skills — must have all", placeholder: "python, jira" },
      { key: "role", label: "Role or title", placeholder: "QA Engineer" },
      { key: "company", label: "Company", placeholder: "Acme" },
    ],
  },
  {
    id: "education",
    title: "Education",
    fields: [
      { key: "school", label: "School or institution", placeholder: "ENSA" },
      { key: "degree", label: "Degree or field", placeholder: "Master" },
      { key: "certification", label: "Certification", placeholder: "ISTQB" },
      { key: "language", label: "Spoken language", placeholder: "English" },
    ],
  },
  {
    id: "rh",
    title: "RH follow-up",
    fields: [
      { key: "judgment", label: "RH judgment contains", placeholder: "to keep" },
      { key: "notes", label: "Felt experience contains", placeholder: "good profile" },
      { key: "min_rating", label: "Min rating", type: "number", placeholder: "0-10" },
      { key: "max_rating", label: "Max rating", type: "number", placeholder: "0-10" },
    ],
  },
  {
    id: "ingestion",
    title: "Ingestion",
    fields: [
      { key: "summary", label: "Summary contains", placeholder: "automation" },
      { key: "source_language", label: "CV language", placeholder: "fr or en" },
      { key: "extraction_model", label: "Extraction model", placeholder: "llama3.1" },
      { key: "min_quality", label: "Min AI score", type: "number", placeholder: "0-10" },
      { key: "max_quality", label: "Max AI score", type: "number", placeholder: "0-10" },
      { key: "imported_from", label: "Imported from", type: "date" },
      { key: "imported_to", label: "Imported to", type: "date" },
    ],
  },
];

function isNumeric(key: keyof CandidateFilters) {
  return key === "min_rating" || key === "max_rating" || key === "min_quality" || key === "max_quality";
}

// Counted from the draft, so a tab shows its active criteria even while you work elsewhere.
function filledCount(fields: FieldDef[], draft: Record<string, string>) {
  return fields.filter((field) => (draft[field.key] ?? "").trim() !== "").length;
}

export function CandidateSearch() {
  const [tab, setTab] = useState(GROUPS[0].id);
  const [draft, setDraft] = useState<Record<string, string>>({});
  const [applied, setApplied] = useState<CandidateFilters>({});
  const [matched, setMatched] = useState<number | null>(null);

  const active = Object.keys(applied).length;

  function reset() {
    setDraft({});
    setApplied({});
  }

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const next: Record<string, unknown> = {};
    for (const group of GROUPS) {
      for (const field of group.fields) {
        const raw = (draft[field.key] ?? "").trim();
        if (!raw) continue;
        if (field.key === "skills") {
          const list = raw
            .split(",")
            .map((skill) => skill.trim())
            .filter(Boolean);
          if (list.length) next.skills = list;
        } else if (isNumeric(field.key)) {
          next[field.key] = Number(raw);
        } else {
          next[field.key] = raw;
        }
      }
    }
    setApplied(next as CandidateFilters);
  }

  return (
    <div className="flex w-full flex-col gap-4 px-6 pt-4 pb-10">
      <Card>
        <form onSubmit={submit} onReset={reset}>
          <CardHeader>
            <CardTitle className="flex flex-wrap items-center gap-2">
              <FilterIcon />
              Candidate search
              {matched != null ? (
                <Badge variant="outline" aria-live="polite">
                  {matched} matching
                </Badge>
              ) : null}
              {active ? (
                <Badge variant="secondary">
                  {active} filter{active === 1 ? "" : "s"} applied
                </Badge>
              ) : null}
            </CardTitle>
            <CardDescription>
              Every field narrows the search. Text matches are partial and case-insensitive.
            </CardDescription>
          </CardHeader>
          <CardContent>
            <Tabs value={tab} onValueChange={setTab} className="mt-(--card-spacing)">
              <TabsList variant="line" className="h-auto flex-wrap">
                {GROUPS.map((group) => {
                  const count = filledCount(group.fields, draft);
                  return (
                    <TabsTrigger key={group.id} value={group.id}>
                      {group.title}
                      {count ? (
                        <Badge variant="secondary" className="px-1 py-0 text-[0.65rem]">
                          {count}
                        </Badge>
                      ) : null}
                    </TabsTrigger>
                  );
                })}
              </TabsList>
              {GROUPS.map((group) => (
                <TabsContent key={group.id} value={group.id} className="pt-4">
                  <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
                    {group.fields.map((field) => (
                      <Field key={field.key}>
                        <FieldLabel htmlFor={field.key}>{field.label}</FieldLabel>
                        <Input
                          id={field.key}
                          type={field.type ?? "text"}
                          min={field.type === "number" ? 0 : undefined}
                          max={isNumeric(field.key) ? 10 : undefined}
                          placeholder={field.placeholder}
                          value={draft[field.key] ?? ""}
                          onChange={(event) =>
                            setDraft((current) => ({ ...current, [field.key]: event.target.value }))
                          }
                        />
                      </Field>
                    ))}
                  </div>
                </TabsContent>
              ))}
            </Tabs>
            <div className="mt-4 flex flex-wrap justify-end gap-2 border-t pt-4">
              <Button
                type="reset"
                variant="outline"
                disabled={!active && !Object.keys(draft).length}
              >
                <RotateCcwIcon />
                Reset
              </Button>
              <Button type="submit">
                <SearchIcon />
                Search
              </Button>
            </div>
          </CardContent>
        </form>
      </Card>

      <CandidatesTable filters={applied} onTotal={setMatched} />
    </div>
  );
}
