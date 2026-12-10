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
import { useLanguage } from "@/lib/i18n";
import { draftToFilters, type CandidateFilters } from "@/lib/candidates";
import { CandidatesTable } from "./candidates-table";

type FieldDef = {
  key: keyof CandidateFilters;
  labelKey: string;
  placeholderKey?: string;
  type?: "number" | "date";
};

// One tab per group; mirrors the query params GET /candidates accepts.
// The free-text box lives in the table below and ANDs with these.
const GROUPS: { id: string; titleKey: string; fields: FieldDef[] }[] = [
  {
    id: "identity",
    titleKey: "searchTabIdentity",
    fields: [
      { key: "name", labelKey: "searchFieldFullName", placeholderKey: "searchPlaceholderName" },
      { key: "email", labelKey: "searchFieldEmail", placeholderKey: "searchPlaceholderEmail" },
      { key: "phone", labelKey: "searchFieldPhone", placeholderKey: "searchPlaceholderPhone" },
    ],
  },
  {
    id: "location",
    titleKey: "searchTabLocation",
    fields: [
      { key: "city", labelKey: "searchFieldCity", placeholderKey: "searchPlaceholderCity" },
      { key: "country", labelKey: "searchFieldCountry", placeholderKey: "searchPlaceholderCountry" },
    ],
  },
  {
    id: "experience",
    titleKey: "searchTabExperience",
    fields: [
      { key: "skills", labelKey: "searchFieldSkills", placeholderKey: "searchPlaceholderSkills" },
      { key: "role", labelKey: "searchFieldRole", placeholderKey: "searchPlaceholderRole" },
      { key: "company", labelKey: "searchFieldCompany", placeholderKey: "searchPlaceholderCompany" },
    ],
  },
  {
    id: "education",
    titleKey: "searchTabEducation",
    fields: [
      { key: "school", labelKey: "searchFieldSchool", placeholderKey: "searchPlaceholderSchool" },
      { key: "degree", labelKey: "searchFieldDegree", placeholderKey: "searchPlaceholderDegree" },
      { key: "certification", labelKey: "searchFieldCertification", placeholderKey: "searchPlaceholderCertification" },
      { key: "language", labelKey: "searchFieldLanguage", placeholderKey: "searchPlaceholderLanguage" },
    ],
  },
  {
    id: "rh",
    titleKey: "searchTabRh",
    fields: [
      { key: "judgment", labelKey: "searchFieldJudgment", placeholderKey: "searchPlaceholderJudgment" },
      { key: "notes", labelKey: "searchFieldNotes", placeholderKey: "searchPlaceholderNotes" },
      { key: "min_rating", labelKey: "searchFieldMinRating", placeholderKey: "searchPlaceholderMinRating", type: "number" },
      { key: "max_rating", labelKey: "searchFieldMaxRating", placeholderKey: "searchPlaceholderMaxRating", type: "number" },
    ],
  },
  {
    id: "ingestion",
    titleKey: "searchTabIngestion",
    fields: [
      { key: "summary", labelKey: "searchFieldSummary", placeholderKey: "searchPlaceholderSummary" },
      { key: "source_language", labelKey: "searchFieldSourceLang", placeholderKey: "searchPlaceholderSourceLang" },
      { key: "extraction_model", labelKey: "searchFieldExtractionModel", placeholderKey: "searchPlaceholderExtractionModel" },
      { key: "min_quality", labelKey: "searchFieldMinQuality", placeholderKey: "searchPlaceholderMinQuality", type: "number" },
      { key: "max_quality", labelKey: "searchFieldMaxQuality", placeholderKey: "searchPlaceholderMaxQuality", type: "number" },
      { key: "imported_from", labelKey: "searchFieldImportedFrom", placeholderKey: "searchPlaceholderImportedFrom", type: "date" },
      { key: "imported_to", labelKey: "searchFieldImportedTo", placeholderKey: "searchPlaceholderImportedTo", type: "date" },
    ],
  },
];

// Counted from the draft, so a tab shows its active criteria even while you work elsewhere.
function filledCount(fields: FieldDef[], draft: Record<string, string>) {
  return fields.filter((field) => (draft[field.key] ?? "").trim() !== "").length;
}

export function CandidateSearch() {
  const { t } = useLanguage();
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
    setApplied(draftToFilters(draft));
  }

  return (
    <div className="flex w-full flex-col gap-4 px-6 pt-4 pb-10">
      <Card>
        <form onSubmit={submit} onReset={reset}>
          <CardHeader>
            <CardTitle className="flex flex-wrap items-center gap-2">
              <FilterIcon />
              {t("searchTitle")}
              {matched != null ? (
                <Badge variant="outline" aria-live="polite">
                  {t("searchMatchingBadge", { count: matched })}
                </Badge>
              ) : null}
              {active ? (
                <Badge variant="secondary">
                  {t("searchFiltersAppliedBadge", { count: active })}
                </Badge>
              ) : null}
            </CardTitle>
            <CardDescription>
              {t("searchDesc")}
            </CardDescription>
          </CardHeader>
          <CardContent>
            <Tabs value={tab} onValueChange={setTab} className="mt-(--card-spacing)">
              <TabsList variant="line" className="h-auto flex-wrap">
                {GROUPS.map((group) => {
                  const count = filledCount(group.fields, draft);
                  return (
                    <TabsTrigger key={group.id} value={group.id}>
                      {t(group.titleKey)}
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
                        <FieldLabel htmlFor={field.key}>{t(field.labelKey)}</FieldLabel>
                        <Input
                          id={field.key}
                          type={field.type ?? "text"}
                          min={field.type === "number" ? 0 : undefined}
                          max={field.type === "number" ? 10 : undefined}
                          placeholder={field.placeholderKey ? t(field.placeholderKey) : undefined}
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
                {t("searchResetBtn")}
              </Button>
              <Button type="submit">
                <SearchIcon />
                {t("searchSearchBtn")}
              </Button>
            </div>
          </CardContent>
        </form>
      </Card>

      <CandidatesTable filters={applied} onTotal={setMatched} />
    </div>
  );
}
