"use client";

import { type FormEvent, useRef } from "react";
import { Button } from "@/components/ui/button";
import { SparklesIcon, SendIcon } from "lucide-react";
import { Textarea } from "@/components/ui/textarea";

interface PromptInputProps {
  value: string;
  onChange: (value: string) => void;
  onSubmit: (event: FormEvent<HTMLFormElement>) => void;
  disabled?: boolean;
  busy?: boolean;
  placeholder?: string;
}

export function PromptInput({
  value,
  onChange,
  onSubmit,
  disabled,
  busy,
  placeholder = "Describe the candidate you need…",
}: PromptInputProps) {
  const textareaRef = useRef<HTMLTextAreaElement>(null);

  const handleKeyDown = (event: React.KeyboardEvent<HTMLTextAreaElement>) => {
    if (event.key === "Enter" && !event.shiftKey) {
      event.preventDefault();
      if (value.trim() && !disabled && !busy) {
        event.currentTarget.form?.requestSubmit();
      }
    }
  };

  return (
    <form onSubmit={onSubmit} className="flex flex-col gap-3">
      <Textarea
        ref={textareaRef}
        value={value}
        onChange={(event) => onChange(event.target.value)}
        onKeyDown={handleKeyDown}
        rows={3}
        placeholder={placeholder}
        aria-label="Search prompt"
        disabled={disabled || busy}
        className="resize-none"
      />
      <div className="flex items-center justify-between gap-2">
        <p className="text-xs text-muted-foreground">
          Enter to send, Shift+Enter for a new line.
        </p>
        <Button
          type="submit"
          disabled={disabled || busy || !value.trim()}
          className="gap-2"
        >
          {busy ? (
            <>
              <SparklesIcon className="size-4 animate-spin" />
              Searching…
            </>
          ) : (
            <>
              <SendIcon className="size-4" />
              Search
            </>
          )}
        </Button>
      </div>
    </form>
  );
}