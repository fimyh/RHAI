"use client";

import { Button } from "@/components/ui/button";
import { type CandidateFilters } from "@/lib/candidates";

interface SearchSuggestionsProps {
  onSelect: (prompt: string, filters?: CandidateFilters) => void;
  disabled?: boolean;
}

const SUGGESTIONS: { label: string; prompt: string; filters?: CandidateFilters }[] = [
  {
    label: "Senior devs in Casablanca",
    prompt: "Senior developers in Casablanca with 5+ years experience",
    filters: { city: "Casablanca", min_rating: 7 },
  },
  {
    label: "QA engineers with ISTQB",
    prompt: "QA engineers with ISTQB certification and Python",
    filters: { certification: "ISTQB", skills: ["Python"] },
  },
  {
    label: "React + TypeScript profiles",
    prompt: "Frontend developers with React and TypeScript",
    filters: { skills: ["React", "TypeScript"] },
  },
  {
    label: "High-rated candidates (8+)",
    prompt: "Candidates rated 8 or higher",
    filters: { min_rating: 8 },
  },
  {
    label: "French-speaking profiles",
    prompt: "French-speaking candidates with DevOps skills",
    filters: { source_language: "fr", skills: ["DevOps"] },
  },
  {
    label: "Recent uploads (last 30 days)",
    prompt: "Candidates uploaded in the last 30 days",
    filters: { imported_from: new Date(Date.now() - 30 * 24 * 60 * 60 * 1000).toISOString().split("T")[0] },
  },
];

export function SearchSuggestions({ onSelect, disabled }: SearchSuggestionsProps) {
  return (
    <div className="space-y-3" role="list" aria-label="Suggested searches">
      <p className="text-xs font-medium text-muted-foreground">Suggested searches</p>
      <div className="flex flex-wrap gap-2">
        {SUGGESTIONS.map((suggestion, index) => (
          <Button
            key={index}
            variant="outline"
            size="sm"
            onClick={() => onSelect(suggestion.prompt, suggestion.filters)}
            disabled={disabled}
            className="h-8 gap-1.5 text-xs"
            role="listitem"
          >
            {suggestion.label}
          </Button>
        ))}
      </div>
    </div>
  );
}