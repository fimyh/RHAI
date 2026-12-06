"use client";

import * as React from "react";
import Link from "next/link";
import { BrainCircuitIcon, RefreshCwIcon } from "lucide-react";
import { useSession } from "@/components/app-shell";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import {
  Dialog,
  DialogClose,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
  DialogTrigger,
} from "@/components/ui/dialog";
import { Skeleton } from "@/components/ui/skeleton";
import { Slider } from "@/components/ui/slider";
import { Textarea } from "@/components/ui/textarea";
import { candidateTimeline, type CandidateProfile } from "@/lib/candidates";
import {
  completenessBadgeClass,
  completenessSummary,
  cleanSummary,
  listCompleteness,
  profileCompleteness,
  scoreBadgeClass,
} from "@/lib/candidates";
import { getCandidateProfile, setCandidateFeedback } from "@/lib/documents";
import {
  TimelineHeader,
  TimelineTitle,
  TimelineDate,
  TimelineContent,
  TimelineItem,
  Timeline,
} from "@/components/ui/timeline";

function display(value: string | null | undefined) {
  return value?.trim() ? value : "—";
}

function place(value: { city: string | null; country: string | null } | null | undefined) {
  if (!value) return "—";
  return [value.city, value.country].filter(Boolean).join(", ") || "—";
}

function Block({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <Card>
      <CardHeader className="pb-2">
        <CardTitle className="text-xs font-semibold uppercase tracking-wide text-muted-foreground">
          {title}
        </CardTitle>
      </CardHeader>
      <CardContent className="text-sm">{children}</CardContent>
    </Card>
  );
}

export function CandidateDetails({ documentId }: { documentId: string }) {
  const [profile, setProfile] = React.useState<CandidateProfile | null>(null);
  const [error, setError] = React.useState<string | null>(null);
  const [loading, setLoading] = React.useState(true);
  const [feltExperience, setFeltExperience] = React.useState("");
  const [rhJudgment, setRhJudgment] = React.useState("");
  const [rhRating, setRhRating] = React.useState([0]);
  const [dialogOpen, setDialogOpen] = React.useState(false);
  const [saving, setSaving] = React.useState(false);
  const [saveError, setSaveError] = React.useState<string | null>(null);
  const [reDialogOpen, setReDialogOpen] = React.useState(false);
  const [reBusy, setReBusy] = React.useState(false);
  const [reMessage, setReMessage] = React.useState<string | null>(null);
  const canEdit = (useSession()?.permissions ?? []).includes("edit");
  const canSeePii = (useSession()?.permissions ?? []).includes("view_pii");

  React.useEffect(() => {
    setFeltExperience(profile?.felt_experience ?? "");
    setRhJudgment(profile?.rh_judgment ?? "");
    setRhRating([profile?.rh_rating ?? 0]);
  }, [profile]);

  const saveFeedback = async () => {
    setSaving(true);
    setSaveError(null);
    try {
      await setCandidateFeedback(documentId, {
        felt_experience: feltExperience,
        rh_judgment: rhJudgment,
        rh_rating: rhRating[0],
      });
      setProfile((current) =>
        current
          ? { ...current, felt_experience: feltExperience, rh_judgment: rhJudgment, rh_rating: rhRating[0] }
          : current,
      );
      setDialogOpen(false);
    } catch (cause) {
      setSaveError(cause instanceof Error ? cause.message : "Failed to save feedback");
    } finally {
      setSaving(false);
    }
  };

  const reextract = async () => {
    setReBusy(true);
    setReMessage(null);
    try {
      const response = await fetch(
        `/api/candidates/${encodeURIComponent(documentId)}/reextract`,
        { method: "POST", cache: "no-store" },
      );
      if (!response.ok) {
        const payload = (await response.json().catch(() => null)) as { detail?: string } | null;
        throw new Error(payload?.detail ?? `Re-extract failed (${response.status})`);
      }
      setReMessage("Queued. The worker replaces the extracted fields; your notes and rating stay.");
      setReDialogOpen(false);
    } catch (cause) {
      setReMessage(cause instanceof Error ? cause.message : "Re-extract failed");
    } finally {
      setReBusy(false);
    }
  };

  React.useEffect(() => {
    const controller = new AbortController();
    setProfile(null);
    setError(null);
    setLoading(true);
    getCandidateProfile(documentId, controller.signal)
      .then(setProfile)
      .catch((cause: unknown) => {
        if (!controller.signal.aborted) {
          setError(cause instanceof Error ? cause.message : "Failed to load profile");
        }
      })
      .finally(() => {
        if (!controller.signal.aborted) setLoading(false);
      });
    return () => controller.abort();
  }, [documentId]);

  const completeness = profile ? profileCompleteness(profile) : null;
  const assessment = profile?.quality ?? null;
  const timeline = profile ? candidateTimeline(profile) : [];

  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <div className="flex flex-wrap items-center gap-2">
            <h1 className="text-2xl font-semibold">{profile?.full_name ?? "Candidate details"}</h1>
            {profile ? (
              <>
                {completeness ? (
                  <Badge
                    variant="outline"
                    className={completenessBadgeClass(completeness)}
                    title={completenessSummary(completeness)}
                  >
                    {completeness.complete}/{completeness.total} info
                  </Badge>
                ) : null}
                {assessment?.score != null ? (
                  <Badge variant="outline" className={scoreBadgeClass(assessment.score)}>
                    <BrainCircuitIcon />
                    AI {assessment.score}/10
                  </Badge>
                ) : null}
                <Badge variant="secondary" className="h-auto max-w-full whitespace-normal">
                  {display(profile.rh_judgment)}
                </Badge>
                {profile.rh_rating == null ? (
                  <Badge variant="outline">No rating</Badge>
                ) : (
                  <Badge className={scoreBadgeClass(profile.rh_rating)}>
                    {profile.rh_rating} / 10
                  </Badge>
                )}
              </>
            ) : null}
          </div>
          <p className="text-muted-foreground text-sm">
            Normalized view from candidate_profiles
            {completeness ? ` · ${completenessSummary(completeness)}` : ""}
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          <Dialog open={reDialogOpen} onOpenChange={setReDialogOpen}>
            {canEdit ? (
              <DialogTrigger render={<Button variant="outline" size="sm" />}>
                <RefreshCwIcon />
                Re-extract
              </DialogTrigger>
            ) : null}
            <DialogContent className="sm:max-w-md">
              <DialogHeader>
                <DialogTitle>Re-extract this CV?</DialogTitle>
                <DialogDescription>
                  The worker re-reads the stored PDF and replaces the extracted fields (name, skills,
                  experiences, education). Your notes, felt experience and rating are kept; edits
                  made with the profile editor are lost.
                </DialogDescription>
              </DialogHeader>
              <DialogFooter>
                <DialogClose render={<Button variant="outline" />}>Cancel</DialogClose>
                <Button onClick={() => void reextract()} disabled={reBusy}>
                  {reBusy ? "Queuing…" : "Re-extract"}
                </Button>
              </DialogFooter>
            </DialogContent>
          </Dialog>
          <Dialog open={dialogOpen} onOpenChange={setDialogOpen}>
            {canEdit ? (
              <DialogTrigger render={<Button size="sm" />}>Felt experience &amp; RH judgment</DialogTrigger>
            ) : null}
            <DialogContent className="sm:max-w-md">
              <DialogHeader>
                <DialogTitle>Felt experience &amp; RH judgment</DialogTitle>
                <DialogDescription>Record the felt experience and give your RH judgment.</DialogDescription>
              </DialogHeader>
              <div className="flex flex-col gap-2">
                <label htmlFor="felt-experience" className="text-sm font-medium">
                  Felt experience
                </label>
                <Textarea
                  id="felt-experience"
                  value={feltExperience}
                  onChange={(event) => setFeltExperience(event.target.value)}
                  placeholder="Describe the RH's felt experience"
                />
                <label htmlFor="rh-judgment" className="text-sm font-medium">
                  RH judgment
                </label>
                <Textarea
                  id="rh-judgment"
                  value={rhJudgment}
                  onChange={(event) => setRhJudgment(event.target.value)}
                  placeholder="Give your judgment as RH"
                  maxLength={16}
                />
                <span className="text-muted-foreground text-xs">{rhJudgment.length} / 16</span>
                <div className="flex flex-col gap-2 pt-1">
                  <div className="flex items-center justify-between gap-2">
                    <label htmlFor="rh-rating" className="text-sm font-medium">
                      RH rating
                    </label>
                    <span className="text-sm text-muted-foreground">{rhRating[0]} / 10</span>
                  </div>
                  <Slider
                    id="rh-rating"
                    value={rhRating}
                    onValueChange={(value) => setRhRating(value as number[])}
                    min={0}
                    max={10}
                    step={1}
                  />
                </div>
                {saveError ? <p className="text-sm text-destructive">{saveError}</p> : null}
              </div>
              <DialogFooter>
                <DialogClose render={<Button variant="outline" />}>Cancel</DialogClose>
                <Button onClick={() => void saveFeedback()} disabled={saving}>
                  {saving ? "Saving…" : "Save"}
                </Button>
              </DialogFooter>
            </DialogContent>
          </Dialog>
          <Button variant="outline" size="sm" nativeButton={false} render={<Link href="/candidates" />}>
            Back to candidates
          </Button>
        </div>
      </div>

      {error ? (
        <Alert variant="destructive">
          <AlertTitle>Could not load profile</AlertTitle>
          <AlertDescription>{error}</AlertDescription>
        </Alert>
      ) : null}
      {loading ? <Skeleton className="h-64 w-full" /> : null}

      {profile ? (
        <div className="grid gap-4 md:grid-cols-2">
          <Block title="AI quality assessment">
            {assessment ? (
              <div className="flex flex-col gap-2">
                {assessment.score != null ? (
                  <div className="flex flex-wrap items-center gap-2">
                    <Badge variant="outline" className={scoreBadgeClass(assessment.score)}>
                      {assessment.score}/10
                    </Badge>
                    <span className="text-muted-foreground text-xs">
                      Automatic read of the document, not a judgement of the candidate.
                    </span>
                  </div>
                ) : null}
                {assessment.verdict ? <p>{assessment.verdict}</p> : null}
                {assessment.gaps?.length ? (
                  <div>
                    <p className="text-muted-foreground text-xs font-semibold uppercase">Gaps</p>
                    <ul className="list-disc pl-4">
                      {assessment.gaps.map((gap, index) => (
                        <li key={`${gap}-${index}`}>{gap}</li>
                      ))}
                    </ul>
                  </div>
                ) : null}
                {assessment.flags?.length ? (
                  <div>
                    <p className="text-muted-foreground text-xs font-semibold uppercase">Flags</p>
                    <ul className="list-disc pl-4">
                      {assessment.flags.map((flag, index) => (
                        <li key={`${flag}-${index}`}>{flag}</li>
                      ))}
                    </ul>
                  </div>
                ) : null}
              </div>
            ) : (
              <p className="text-muted-foreground">
                Not assessed. This candidate was extracted offline or with an older prompt — re-run
                with <span className="font-mono text-xs">LLM_ENABLED=true</span> and{" "}
                <span className="font-mono text-xs">
                  uv run python -m scripts.extract_candidates --force
                </span>
                .
              </p>
            )}
          </Block>

          <Block title="Contact">
            <p>
              <span
                className={canSeePii ? undefined : "select-none blur-[3px]"}
                title={canSeePii ? undefined : "Hidden for guests"}
              >
                {display(profile.contact.email)}
              </span>
            </p>
            <p className="text-muted-foreground">{place(profile.contact.location)}</p>
            {profile.first_name || profile.last_name ? (
              <p className="text-muted-foreground mt-1">
                {display(profile.first_name)} {display(profile.last_name)}
              </p>
            ) : null}
          </Block>

          <Block title="Summary">
            {profile.summary?.trim() ? (
              <div className="flex flex-col gap-2">
                {cleanSummary(profile.summary).split("\n").filter(Boolean).map((para, index) => (
                  <p key={index} className="text-sm leading-relaxed">
                    {para}
                  </p>
                ))}
              </div>
            ) : (
              <p className="text-muted-foreground">—</p>
            )}
          </Block>

          <Block title="Timeline">
            {timeline.length ? (
              <Timeline defaultValue={timeline.length} className="w-full">
                {timeline.map((entry, index) => {
                  const step = index + 1
                  return (
                    <TimelineItem key={`${entry.kind}-${entry.title}-${index}`} step={step}>
                      <TimelineHeader>
                        <TimelineDate>
                          {[entry.start, entry.end ?? (entry.current ? "Present" : null)]
                            .filter(Boolean)
                            .join(" – ") || "undated"}
                        </TimelineDate>
                        <TimelineTitle>
                          {entry.title}{" "}
                          {entry.subtitle && (
                            <span className="text-muted-foreground ml-1 text-xs">
                              · {entry.subtitle}
                            </span>
                          )}
                        </TimelineTitle>
                      </TimelineHeader>
                      <TimelineContent>{entry.kind}</TimelineContent>
                    </TimelineItem>
                )})}
              </Timeline>
            ) : (
              <p className="text-muted-foreground">Nothing dated yet.</p>
            )}
          </Block>

          <Block title="Work experience">
            {profile.work_experience.length ? (
              <div className="flex flex-col gap-2">
                {profile.work_experience.map((job, index) => (
                  <div key={`${job.company ?? "job"}-${index}`} className="rounded-md border p-3">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="font-medium">{display(job.job_title)}</span>
                      <span className="text-muted-foreground">at {display(job.company)}</span>
                      {job.is_current ? <Badge variant="secondary">Current</Badge> : null}
                    </div>
                    <p className="text-muted-foreground mt-1 text-xs">
                      {[job.start_date, job.end_date ?? "Present"].filter(Boolean).join(" – ")} ·{" "}
                      {place(job.location)}
                    </p>
                    {job.responsibilities.length ? (
                      <ul className="mt-2 list-disc pl-4">
                        {job.responsibilities.map((item, i) => (
                          <li key={`${item}-${i}`}>{item}</li>
                        ))}
                      </ul>
                    ) : null}
                  </div>
                ))}
              </div>
            ) : (
              <p className="text-muted-foreground">No experience extracted.</p>
            )}
          </Block>

          <Block title="Skills">
            {profile.skills.length ? (
              <div className="flex flex-wrap gap-1">
                {profile.skills.map((skill) => (
                  <Badge key={skill} variant="secondary">
                    {skill}
                  </Badge>
                ))}
              </div>
            ) : (
              <p className="text-muted-foreground">—</p>
            )}
          </Block>

          <Block title="Education">
            {profile.education.length ? (
              <ul className="list-disc pl-4">
                {profile.education.map((entry, index) => (
                  <li key={`${entry.institution ?? "school"}-${index}`}>
                    {display(entry.degree)} · {display(entry.institution)}
                    {entry.field ? ` · ${entry.field}` : ""}
                  </li>
                ))}
              </ul>
            ) : (
              <p className="text-muted-foreground">—</p>
            )}
          </Block>

          <Block title="Certifications">
            {profile.certifications.length ? (
              <ul className="list-disc pl-4">
                {profile.certifications.map((entry, index) => (
                  <li key={`${entry.name ?? "cert"}-${index}`}>
                    {display(entry.name)}
                    {entry.issuer ? ` · ${entry.issuer}` : ""}
                    {entry.date ? ` · ${entry.date}` : ""}
                  </li>
                ))}
              </ul>
            ) : (
              <p className="text-muted-foreground">—</p>
            )}
          </Block>

          <Block title="Languages">
            {profile.languages.length ? (
              <ul className="list-disc pl-4">
                {profile.languages.map((entry, index) => (
                  <li key={`${entry.language ?? "lang"}-${index}`}>
                    {display(entry.language)} · {display(entry.level)}
                  </li>
                ))}
              </ul>
            ) : (
              <p className="text-muted-foreground">—</p>
            )}
          </Block>

          <Block title="Links">
            {profile.links.length ? (
              <ul className="list-disc pl-4">
                {profile.links.map((link) => (
                  <li key={link} className="break-all">
                    {link}
                  </li>
                ))}
              </ul>
            ) : (
              <p className="text-muted-foreground">—</p>
            )}
          </Block>

          <Block title="Extraction">
            <p>
              {display(profile.metadata.extraction_model)} · {display(profile.metadata.prompt_version)}
            </p>
            <p className="text-muted-foreground">
              source {display(profile.metadata.source_language)} / extracted{" "}
              {display(profile.metadata.extracted_language)} · {display(profile.metadata.schema_version)}
            </p>
          </Block>
        </div>
      ) : null}
    </div>
  );
}
