"use client";

import * as React from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useSession } from "@/components/app-shell";
import { useLanguage } from "@/lib/i18n";
import {
  columnVisibilityFeature,
  createColumnHelper,
  flexRender,
  metaHelper,
  tableFeatures,
  useTable,
} from "@tanstack/react-table";

type TableMeta = {
  onChanged: () => void;
  archivedOnly: boolean;
  toggleFavorite: (documentId: string) => Promise<void>;
};
import {
  ArchiveIcon,
  BookmarkCheckIcon,
  BookmarkIcon,
  EyeIcon,
  FileScanIcon,
  FileTextIcon,
  MapPinOffIcon,
  MoreHorizontalIcon,
  PencilIcon,
  PlusIcon,
  RefreshCwIcon,
  ScalingIcon,
  Trash2Icon,
  UserRoundExclamationPointIcon,
  UserStarIcon,
} from "lucide-react";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { ButtonGroup } from "@/components/ui/button-group";
import { Card, CardAction, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Checkbox } from "@/components/ui/checkbox";
import {
  Dialog,
  DialogClose,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuGroup,
  DropdownMenuItem,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { Input } from "@/components/ui/input";
import {
  Sheet,
  SheetContent,
  SheetHeader,
  SheetTitle,
} from "@/components/ui/sheet";
import { Skeleton } from "@/components/ui/skeleton";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { Textarea } from "@/components/ui/textarea";
import type { CandidateFilters, CandidateListItem, CandidateProfile } from "@/lib/candidates";
import { completenessBadgeClass, completenessSummary, cleanSummary, listCompleteness, profileCompleteness, scoreBadgeClass } from "@/lib/candidates";
import {
  deleteCandidate,
  getCandidateProfile,
  listCandidates,
  setCandidateFavorite,
  updateCandidateProfile,
} from "@/lib/documents";

const PAGE_SIZE = 5;
const COLUMN_WIDTHS: Record<string, string> = {
  full_name: "16%",
  quality: "11%",
  location: "16%",
  role: "33%",
  extraction_model: "12%",
  profile: "12%",
};
const features = tableFeatures({
  columnVisibilityFeature,
  tableMeta: metaHelper<TableMeta>(),
});

const columnHelper = createColumnHelper<typeof features, CandidateListItem>();

function display(value: string | null | undefined) {
  return value?.trim() ? value : "—";
}

function latestRole(candidate: CandidateListItem) {
  const exp = candidate.experiences[0];
  if (!exp) return "—";
  return [exp.title, exp.company].filter(Boolean).join(" at ") || "—";
}

function place(location: { city: string | null; country: string | null } | null) {
  if (!location) return "—";
  return [location.city, location.country].filter(Boolean).join(", ") || "—";
}

const asLines = (values: string[] | undefined) => (values ?? []).join("\n");
const fromLines = (value: string) => value.split("\n").map((line) => line.trim()).filter(Boolean);
const dateInput = (value: string | null | undefined) => value?.slice(0, 10) ?? "";

function TextField({
  label,
  value,
  onChange,
}: {
  label: string;
  value: string | null | undefined;
  onChange: (value: string) => void;
}) {
  return (
    <label className="flex flex-col gap-1 text-sm">
      <span className="text-muted-foreground text-xs">{label}</span>
      <Input value={value ?? ""} onChange={(event) => onChange(event.target.value)} />
    </label>
  );
}

function ProfileDetails({
  documentId,
  editing,
  onEditingChange,
  onSaved,
}: {
  documentId: string;
  editing: boolean;
  onEditingChange: (editing: boolean) => void;
  onSaved: () => void;
}) {
  const { t } = useLanguage();
  const [profile, setProfile] = React.useState<CandidateProfile | null>(null);
  const [draft, setDraft] = React.useState<CandidateProfile | null>(null);
  const [error, setError] = React.useState<string | null>(null);
  const [loading, setLoading] = React.useState(true);
  const [saving, setSaving] = React.useState(false);
  const [saveError, setSaveError] = React.useState<string | null>(null);
  const canEdit = (useSession()?.permissions ?? []).includes("edit");
  const canSeePii = (useSession()?.permissions ?? []).includes("view_pii");

  React.useEffect(() => {
    const controller = new AbortController();
    setProfile(null);
    setDraft(null);
    setError(null);
    setSaveError(null);
    setLoading(true);
    getCandidateProfile(documentId, controller.signal)
      .then((value) => {
        setProfile(value);
        setDraft(value);
      })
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

  const updateDraft = (patch: Partial<CandidateProfile>) =>
    setDraft((current) => (current ? { ...current, ...patch } : current));

  const setExperience = (
    index: number,
    patch: Partial<CandidateProfile["work_experience"][number]>,
  ) =>
    setDraft((current) =>
      current
        ? {
            ...current,
            work_experience: current.work_experience.map((job, i) =>
              i === index ? { ...job, ...patch } : job,
            ),
          }
        : current,
    );

  const setEducation = (index: number, patch: Partial<CandidateProfile["education"][number]>) =>
    setDraft((current) =>
      current
        ? {
            ...current,
            education: current.education.map((entry, i) => (i === index ? { ...entry, ...patch } : entry)),
          }
        : current,
    );

  const save = async () => {
    if (!draft) return;
    setSaving(true);
    setSaveError(null);
    try {
      const updated = await updateCandidateProfile(documentId, draft);
      setProfile(updated);
      setDraft(updated);
      onEditingChange(false);
      onSaved();
    } catch (cause) {
      setSaveError(cause instanceof Error ? cause.message : "Failed to save profile");
    } finally {
      setSaving(false);
    }
  };

  return (
    <SheetContent className="overflow-y-auto">
      <SheetHeader className="flex-row items-start justify-between gap-2 space-y-0">
        <div>
          <SheetTitle>{profile?.full_name ?? "Candidate profile"}</SheetTitle>
        </div>
        <div className="-mt-1 mr-8 flex gap-1">
          {profile && !editing && canEdit ? (
            <Button
              variant="ghost"
              size="icon-sm"
              aria-label="Edit profile"
              title="Edit profile"
              onClick={() => onEditingChange(true)}
            >
              <PencilIcon />
            </Button>
          ) : null}
          <Button
            variant="ghost"
            size="icon-sm"
            nativeButton={false}
            render={<Link href={`/candidates/${documentId}`} />}
            aria-label="Open candidate details"
            title="Open candidate details"
          >
            <ScalingIcon />
          </Button>
        </div>
      </SheetHeader>
      <div className="flex flex-col gap-5 px-4 pb-6">
        {error ? (
          <Alert variant="destructive">
            <AlertTitle>Could not load profile</AlertTitle>
            <AlertDescription>{error}</AlertDescription>
          </Alert>
        ) : null}
        {loading ? <Skeleton className="h-40 w-full" /> : null}
        {editing && draft ? (
          <div className="flex flex-col gap-4">
            <div className="grid gap-2 sm:grid-cols-2">
              <TextField label="Full name" value={draft.full_name} onChange={(v) => updateDraft({ full_name: v })} />
              <TextField label="Email" value={draft.contact.email} onChange={(v) => updateDraft({ contact: { ...draft.contact, email: v } })} />
              <TextField label="First name" value={draft.first_name} onChange={(v) => updateDraft({ first_name: v })} />
              <TextField label="Last name" value={draft.last_name} onChange={(v) => updateDraft({ last_name: v })} />
              <TextField
                label="City"
                value={draft.contact.location?.city}
                onChange={(v) => updateDraft({ contact: { ...draft.contact, location: { city: v, country: draft.contact.location?.country ?? null } } })}
              />
              <TextField
                label="Country"
                value={draft.contact.location?.country}
                onChange={(v) => updateDraft({ contact: { ...draft.contact, location: { city: draft.contact.location?.city ?? null, country: v } } })}
              />
            </div>
            <label className="flex flex-col gap-1 text-sm">
              <span className="text-muted-foreground text-xs">{t("summary")}</span>
              <Textarea value={draft.summary ?? ""} onChange={(event) => updateDraft({ summary: event.target.value })} />
            </label>
            <label className="flex flex-col gap-1 text-sm">
              <span className="text-muted-foreground text-xs">{t("skills")} ({t("onePerLine") || "one per line"})</span>
              <Textarea value={asLines(draft.skills)} onChange={(event) => updateDraft({ skills: fromLines(event.target.value) })} />
            </label>
            <section className="flex flex-col gap-2">
              <div className="flex items-center justify-between gap-2">
                <h3 className="text-xs font-semibold uppercase tracking-wide text-muted-foreground">{t("experience")}</h3>
                <Button
                  variant="outline"
                  size="sm"
                  onClick={() => updateDraft({ work_experience: [...draft.work_experience, { job_title: null, company: null, location: null, start_date: null, end_date: null, is_current: false, responsibilities: [] }] })}
                >
                  <PlusIcon data-icon="inline-start" />
                  {t("add")}
                </Button>
              </div>
              {draft.work_experience.map((job, index) => (
                <div key={index} className="flex flex-col gap-2 rounded-md border p-3">
                  <div className="flex justify-end">
                    <Button
                      variant="ghost"
                      size="icon-sm"
                      aria-label={`Remove experience ${index + 1}`}
                      onClick={() => updateDraft({ work_experience: draft.work_experience.filter((_, i) => i !== index) })}
                    >
                      <Trash2Icon />
                    </Button>
                  </div>
                  <div className="grid gap-2 sm:grid-cols-2">
                    <TextField label="Title" value={job.job_title} onChange={(v) => setExperience(index, { job_title: v })} />
                    <TextField label="Company" value={job.company} onChange={(v) => setExperience(index, { company: v })} />
                    <TextField label="City" value={job.location?.city} onChange={(v) => setExperience(index, { location: { city: v, country: job.location?.country ?? null } })} />
                    <TextField label="Country" value={job.location?.country} onChange={(v) => setExperience(index, { location: { city: job.location?.city ?? null, country: v } })} />
                    <label className="flex flex-col gap-1 text-sm">
                      <span className="text-muted-foreground text-xs">{t("start")}</span>
                      <Input type="date" value={dateInput(job.start_date)} onChange={(event) => setExperience(index, { start_date: event.target.value })} />
                    </label>
                    <label className="flex flex-col gap-1 text-sm">
                      <span className="text-muted-foreground text-xs">{t("end")}</span>
                      <Input type="date" value={dateInput(job.end_date)} onChange={(event) => setExperience(index, { end_date: event.target.value })} />
                    </label>
                  </div>
                  <label className="flex items-center gap-2 text-sm">
                    <Checkbox
                      checked={job.is_current}
                      onCheckedChange={(checked) => setExperience(index, { is_current: checked === true })}
                    />
                    {t("currentPosition") || "Current position"}
                  </label>
                  <label className="flex flex-col gap-1 text-sm">
                    <span className="text-muted-foreground text-xs">{t("responsibilities")} ({t("onePerLine") || "one per line"})</span>
                    <Textarea value={asLines(job.responsibilities)} onChange={(event) => setExperience(index, { responsibilities: fromLines(event.target.value) })} />
                  </label>
                </div>
              ))}
            </section>
            <section className="flex flex-col gap-2">
              <div className="flex items-center justify-between gap-2">
                <h3 className="text-xs font-semibold uppercase tracking-wide text-muted-foreground">{t("education")}</h3>
                <Button
                  variant="outline"
                  size="sm"
                  onClick={() => updateDraft({ education: [...draft.education, { institution: null, degree: null, field: null, start_date: null, end_date: null }] })}
                >
                  <PlusIcon data-icon="inline-start" />
                  {t("add")}
                </Button>
              </div>
              {draft.education.map((entry, index) => (
                <div key={index} className="flex flex-col gap-2 rounded-md border p-3">
                  <div className="flex justify-end">
                    <Button
                      variant="ghost"
                      size="icon-sm"
                      aria-label={`Remove education ${index + 1}`}
                      onClick={() => updateDraft({ education: draft.education.filter((_, i) => i !== index) })}
                    >
                      <Trash2Icon />
                    </Button>
                  </div>
                  <div className="grid gap-2 sm:grid-cols-2">
                    <TextField label="Institution" value={entry.institution} onChange={(v) => setEducation(index, { institution: v })} />
                    <TextField label="Degree" value={entry.degree} onChange={(v) => setEducation(index, { degree: v })} />
                    <TextField label="Field" value={entry.field} onChange={(v) => setEducation(index, { field: v })} />
                    <label className="flex flex-col gap-1 text-sm">
                      <span className="text-muted-foreground text-xs">Start</span>
                      <Input type="date" value={dateInput(entry.start_date)} onChange={(event) => setEducation(index, { start_date: event.target.value })} />
                    </label>
                    <label className="flex flex-col gap-1 text-sm">
                      <span className="text-muted-foreground text-xs">End</span>
                      <Input type="date" value={dateInput(entry.end_date)} onChange={(event) => setEducation(index, { end_date: event.target.value })} />
                    </label>
                  </div>
                </div>
              ))}
            </section>
            {saveError ? <p className="text-sm text-destructive">{saveError}</p> : null}
            <div className="flex justify-end gap-2">
              <Button variant="outline" onClick={() => { setDraft(profile); setSaveError(null); onEditingChange(false); }} disabled={saving}>
                {t("cancel")}
              </Button>
              <Button onClick={() => void save()} disabled={saving}>
                {saving ? (t("saving") || "Saving…") : (t("saveProfile") || "Save profile")}
              </Button>
            </div>
          </div>
        ) : null}
        {profile && !editing ? (
          <>
            <section className="flex flex-col gap-1">
              <h3 className="text-xs font-semibold uppercase tracking-wide text-muted-foreground">{t("contact")}</h3>
              <p className="text-sm">
                <span
                  className={canSeePii ? undefined : "select-none blur-[3px]"}
                  title={canSeePii ? undefined : (t("hiddenForGuests") || "Hidden for guests")}
                >
                  {display(profile.contact.email)}
                </span>{" "}
                · {place(profile.contact.location)}
              </p>
            </section>

            {profile.summary?.trim() ? (
              <section className="flex flex-col gap-1">
                <h3 className="text-xs font-semibold uppercase tracking-wide text-muted-foreground">{t("summary")}</h3>
                <div className="flex flex-col gap-2 text-sm">
                  {cleanSummary(profile.summary).split("\n").filter(Boolean).map((para, index) => (
                    <p key={index} className="text-sm leading-relaxed">
                      {para}
                    </p>
                  ))}
                </div>
              </section>
            ) : null}

            <section className="flex flex-col gap-2">
              <h3 className="text-xs font-semibold uppercase tracking-wide text-muted-foreground">{t("experience")}</h3>
              {profile.work_experience.length ? (
                profile.work_experience.map((job, index) => (
                  <div key={`${job.company ?? "job"}-${index}`} className="rounded-md border p-3">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="font-medium">{display(job.job_title)}</span>
                      <span className="text-muted-foreground">{t("at") || "at"} {display(job.company)}</span>
                      {job.is_current ? <Badge variant="secondary">{t("current") || "Current"}</Badge> : null}
                    </div>
                    <p className="text-muted-foreground mt-1 text-xs">
                      {[job.start_date, job.end_date ?? (t("present") || "Present")].filter(Boolean).join(" – ")} · {place(job.location)}
                    </p>
                    {job.responsibilities.length ? (
                      <ul className="mt-2 list-disc pl-4 text-sm">
                        {job.responsibilities.map((responsibility, i) => (
                          <li key={`${responsibility}-${i}`}>{responsibility}</li>
                        ))}
                      </ul>
                    ) : null}
                  </div>
                ))
              ) : (
                <p className="text-muted-foreground text-sm">{t("noExperience") || "No experience extracted."}</p>
              )}
            </section>

            <section className="flex flex-col gap-2">
              <h3 className="text-xs font-semibold uppercase tracking-wide text-muted-foreground">{t("skills")}</h3>
              <div className="flex flex-wrap gap-1">
                {profile.skills.length ? (
                  profile.skills.map((skill) => <Badge key={skill} variant="secondary">{skill}</Badge>)
                ) : (
                  <span className="text-muted-foreground text-sm">—</span>
                )}
              </div>
            </section>

            {profile.quality ? (
              <section className="flex flex-col gap-1">
                <h3 className="text-xs font-semibold uppercase tracking-wide text-muted-foreground">{t("aiQuality") || "AI quality"}</h3>
                {profile.quality.score != null ? (
                  <Badge variant="outline" className={scoreBadgeClass(profile.quality.score)}>
                    {profile.quality.score}/10
                  </Badge>
                ) : null}
                {profile.quality.verdict ? <p className="text-sm">{profile.quality.verdict}</p> : null}
                {profile.quality.gaps?.length ? (
                  <p className="text-muted-foreground text-xs">{t("gaps") || "Gaps"}: {profile.quality.gaps.join("; ")}</p>
                ) : null}
                {profile.quality.flags?.length ? (
                  <p className="text-muted-foreground text-xs">{t("flags") || "Flags"}: {profile.quality.flags.join("; ")}</p>
                ) : null}
              </section>
            ) : null}

            {profile.education.length ? (
              <section className="flex flex-col gap-1">
                <h3 className="text-xs font-semibold uppercase tracking-wide text-muted-foreground">{t("education")}</h3>
                {profile.education.map((entry, index) => (
                  <p key={`${entry.institution ?? "school"}-${index}`} className="text-sm">
                    {display(entry.degree)} · {display(entry.institution)}
                  </p>
                ))}
              </section>
            ) : null}

            {profile.certifications.length ? (
              <section className="flex flex-col gap-1">
                <h3 className="text-xs font-semibold uppercase tracking-wide text-muted-foreground">{t("certifications")}</h3>
                {profile.certifications.map((entry, index) => (
                  <p key={`${entry.name ?? "cert"}-${index}`} className="text-sm">{display(entry.name)}</p>
                ))}
              </section>
            ) : null}

            {profile.languages.length ? (
              <section className="flex flex-col gap-1">
                <h3 className="text-xs font-semibold uppercase tracking-wide text-muted-foreground">{t("languages")}</h3>
                {profile.languages.map((entry, index) => (
                  <p key={`${entry.language ?? "lang"}-${index}`} className="text-sm">
                    {display(entry.language)} · {display(entry.level)}
                  </p>
                ))}
              </section>
            ) : null}

            <section className="flex flex-col gap-1">
              <h3 className="text-xs font-semibold uppercase tracking-wide text-muted-foreground">{t("extraction")}</h3>
              <p className="text-sm">
                {display(profile.metadata.extraction_model)} · {display(profile.metadata.prompt_version)}
              </p>
              <p className="text-muted-foreground text-xs">
                {t("source") || "source"} {display(profile.metadata.source_language)} / {t("extracted") || "extracted"} {display(profile.metadata.extracted_language)} · {display(profile.metadata.schema_version)}
              </p>
            </section>
          </>
        ) : null}
      </div>
    </SheetContent>
  );
}

function CandidateActions({
  documentId,
  favorite,
  onChanged,
}: {
  documentId: string;
  favorite: boolean;
  onChanged: () => void;
}) {
  const router = useRouter();
  const { t } = useLanguage();
  const canEdit = (useSession()?.permissions ?? []).includes("edit");
  const [open, setOpen] = React.useState(false);
  const [editing, setEditing] = React.useState(false);
  const [confirmOpen, setConfirmOpen] = React.useState(false);
  const [saved, setSaved] = React.useState(favorite);
  const [pending, setPending] = React.useState(false);
  const [deleting, setDeleting] = React.useState(false);
  const [error, setError] = React.useState<string | null>(null);
  const [deleteError, setDeleteError] = React.useState<string | null>(null);

  React.useEffect(() => setSaved(favorite), [favorite]);

  const toggleFavorite = async () => {
    const next = !saved;
    setPending(true);
    setError(null);
    try {
      await setCandidateFavorite(documentId, next);
      setSaved(next);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Failed to save favorite");
    } finally {
      setPending(false);
    }
  };

  const remove = async () => {
    setDeleting(true);
    setDeleteError(null);
    try {
      await deleteCandidate(documentId);
      setConfirmOpen(false);
      setOpen(false);
      onChanged();
    } catch (cause) {
      setDeleteError(cause instanceof Error ? cause.message : "Failed to delete candidate");
    } finally {
      setDeleting(false);
    }
  };

  return (
    <>
      <Sheet
        open={open}
        onOpenChange={(next) => {
          setOpen(next);
          if (!next) setEditing(false);
        }}
      >
        <ButtonGroup aria-label={t("actions") || "Candidate actions"}>
          <Button
            variant="outline"
            size="icon-sm"
            className="cursor-pointer"
            aria-label={t("view") || "View details"}
            title={t("view") || "View details"}
            onClick={() => {
              setEditing(false);
              setOpen(true);
            }}
          >
            <EyeIcon />
          </Button>
          {canEdit ? (
            <DropdownMenu>
              <DropdownMenuTrigger
                render={
                  <Button
                    variant="outline"
                    size="icon-sm"
                    className="cursor-pointer"
                    aria-label={t("moreActions") || "More actions"}
                  />
                }
              >
                <MoreHorizontalIcon />
              </DropdownMenuTrigger>
              <DropdownMenuContent align="end" className="w-max min-w-max">
                <DropdownMenuGroup>
                  <DropdownMenuItem onClick={() => router.push(`/candidates/${documentId}`)}>
                    <FileTextIcon />
                    {t("openDetails") || "Open details page"}
                  </DropdownMenuItem>
                  <DropdownMenuItem
                    onClick={() => void toggleFavorite()}
                    disabled={pending}
                    aria-pressed={saved}
                  >
                    {saved ? <BookmarkCheckIcon /> : <BookmarkIcon />}
                    {saved ? (t("removeFromFavorites") || "Remove from favorites") : (t("addToFavorites") || "Add to favorites")}
                  </DropdownMenuItem>
                  {error ? <DropdownMenuItem disabled>{error}</DropdownMenuItem> : null}
                  <DropdownMenuItem
                    onClick={() => {
                      setEditing(true);
                      setOpen(true);
                    }}
                  >
                    <PencilIcon />
                    {t("editProfile") || "Edit profile"}
                  </DropdownMenuItem>
                </DropdownMenuGroup>
                <DropdownMenuSeparator />
                <DropdownMenuItem
                  variant="destructive"
                  onClick={() => {
                    setOpen(false);
                    setDeleteError(null);
                    setConfirmOpen(true);
                  }}
                >
                  <Trash2Icon />
                  {t("deleteProfile") || "Delete profile"}
                </DropdownMenuItem>
              </DropdownMenuContent>
            </DropdownMenu>
          ) : null}
        </ButtonGroup>
        <ProfileDetails
          documentId={documentId}
          editing={editing}
          onEditingChange={setEditing}
          onSaved={onChanged}
        />
      </Sheet>
      <Dialog open={confirmOpen} onOpenChange={setConfirmOpen}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>{t("deleteCandidate") || "Delete candidate?"}</DialogTitle>
            <DialogDescription>
              {t("deleteConfirm") || "The candidate will be archived and its PDF and markdown moved to <code>archive/</code>. This cannot be undone from the UI."}
            </DialogDescription>
          </DialogHeader>
          {deleteError ? <p className="text-sm text-destructive">{deleteError}</p> : null}
          <DialogFooter>
            <DialogClose render={<Button variant="outline" />}>{t("cancel")}</DialogClose>
            <Button variant="destructive" onClick={() => void remove()} disabled={deleting}>
              {deleting ? (t("deleting") || "Deleting…") : t("delete")}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </>
  );
}
export function CandidatesTable({
  favoritesOnly = false,
  archivedOnly = false,
  filters,
  onTotal,
  onFavoriteChange,
  initialCandidates,
  initialTotal,
}: {
  favoritesOnly?: boolean;
  archivedOnly?: boolean;
  filters?: CandidateFilters;
  onTotal?: (total: number) => void;
  onFavoriteChange?: (documentId: string, favorite: boolean) => void;
  initialCandidates?: CandidateListItem[];
  initialTotal?: number;
}) {
  const { t } = useLanguage();

  const columns = React.useMemo(
    () =>
      columnHelper.columns([
        columnHelper.accessor("full_name", {
          header: t("name"),
    cell: ({ row, table }) => {
      const name = display(row.original.full_name);
      const docId = row.original.document_id;
      const isFav = row.original.favorite ?? false;
      // Access the toggle from table options meta (set by CandidatesTable)
      const meta = table.options.meta as TableMeta | undefined;
      const toggleFavorite = meta?.toggleFavorite;

      return (
        <span className="inline-flex items-center gap-1">
          {name === "—" || table.options.meta?.archivedOnly ? (
            <span className="font-medium">{name}</span>
          ) : (
            <Link
              href={`/candidates/${docId}`}
              className="font-medium underline-offset-4 hover:underline"
            >
              {name}
            </Link>
          )}
          <button
            onClick={() => toggleFavorite?.(docId)}
            className={`size-7 shrink-0 rounded hover:bg-accent transition-colors ${
              isFav ? "text-[#FFC85C]" : "text-muted-foreground/50 hover:text-[#FFC85C]"
            }`}
            aria-label={isFav ? "Remove from favorites" : "Add to favorites"}
            aria-pressed={isFav}
            title={isFav ? "Remove from favorites" : "Add to favorites"}
          >
            <UserStarIcon
              className={`size-4 ${isFav ? "fill-current" : ""}`}
              role="img"
              aria-hidden="true"
            />
          </button>
          {row.original.duplicate_of ? (
            <Badge
              variant="outline"
              className="border-amber-500/50 text-amber-700 dark:text-amber-400"
              title="Same email or phone as another active candidate"
            >
              Duplicate
            </Badge>
          ) : null}
        </span>
      );
    },
  }),
  columnHelper.display({
    id: "quality",
    header: "Quality",
    enableHiding: false,
    cell: ({ row }) => {
      const completeness = listCompleteness(row.original);
      const score = row.original.quality_score;
      return (
        <span className="inline-flex items-center gap-1">
          <Badge
            variant="outline"
            className={completenessBadgeClass(completeness)}
            title={completenessSummary(completeness)}
          >
            {completeness.complete}/{completeness.total}
          </Badge>
          {score == null ? (
            <Badge
              variant="outline"
              className="text-muted-foreground"
              title="No AI assessment — extracted offline or before the cv-json-v5 prompt"
            >
              AI —
            </Badge>
          ) : (
            <Badge
              variant="outline"
              className={scoreBadgeClass(score)}
              title="AI read of the document, not a judgement of the candidate"
            >
              AI {score}/10
            </Badge>
          )}
        </span>
      );
    },
  }),
  columnHelper.accessor("location", {
    header: "Location",
    enableHiding: false,
    cell: (info) => {
      const value = info.getValue();
      return value?.trim() ? (
        value
      ) : (
        <span title="No location">
          <MapPinOffIcon className="size-4 text-muted-foreground" role="img" aria-label="No location" />
        </span>
      );
    },
  }),
  columnHelper.display({
    id: "role",
    header: "Latest role",
    cell: ({ row }) => {
      const role = latestRole(row.original);
      return role === "—" ? (
        <span title="No latest role">
          <UserRoundExclamationPointIcon
            className="size-4 text-muted-foreground"
            role="img"
            aria-label="No latest role"
          />
        </span>
      ) : (
        role
      );
    },
  }),
  columnHelper.accessor("extraction_model", {
    header: t("extraction"),
    enableHiding: false,
    cell: ({ row }) => {
      const ocr = row.original.converter === "rapidocr";
      const label = ocr ? t("extractionOcr") : t("extractionText");
      return (
        <span title={label}>
          {ocr ? (
            <FileScanIcon className="size-4 text-muted-foreground" role="img" aria-label={label} />
          ) : (
            <FileTextIcon className="size-4 text-muted-foreground" role="img" aria-label={label} />
          )}
        </span>
      );
    },
  }),
  columnHelper.display({
    id: "profile",
    header: t("actions"),
    cell: ({ row, table }) =>
      table.options.meta?.archivedOnly ? (
        <ArchiveIcon className="size-4 text-orange-500" role="img" aria-label={t("archivedCandidate")} />
      ) : (
        <CandidateActions
          documentId={row.original.document_id}
          favorite={row.original.favorite ?? false}
          onChanged={() => table.options.meta?.onChanged()}
        />
      ),
  }),
]), [t]);

  const router = useRouter();
  const canViewArchived = (useSession()?.permissions ?? []).includes("view_archived");
  const [data, setData] = React.useState<CandidateListItem[]>(initialCandidates ?? []);
  const [total, setTotal] = React.useState(initialTotal ?? 0);
  const [error, setError] = React.useState<string | null>(null);
  const [loading, setLoading] = React.useState(!initialCandidates);
  const [filter, setFilter] = React.useState("");
  const [query, setQuery] = React.useState("");
  const [page, setPage] = React.useState(1);

  React.useEffect(() => {
    const t = setTimeout(() => {
      setPage(1);
      setQuery(filter.trim());
    }, 300);
    return () => clearTimeout(t);
  }, [filter]);

  const load = React.useCallback(
    async (signal?: AbortSignal) => {
      // If initial data was provided, don't load again unless user interacts
      if (initialCandidates && !query && !filter && page === 1) {
        return;
      }
      setLoading(true);
      setError(null);
      try {
        const res = await listCandidates({
          q: query,
          favorite: favoritesOnly ? true : undefined,
          archived: archivedOnly || undefined,
          filters,
          page,
          pageSize: PAGE_SIZE,
          signal,
        });
        setData(res.items);
        setTotal(res.total);
        onTotal?.(res.total);
      } catch (cause) {
        if (signal?.aborted) return;
        setError(cause instanceof Error ? cause.message : "Failed to load candidates");
      } finally {
        if (!signal?.aborted) setLoading(false);
      }
    },
    [query, page, favoritesOnly, archivedOnly, filters, onTotal, initialCandidates],
  );

  // Toggle favorite - updates local state and calls API
  const toggleFavorite = React.useCallback(async (documentId: string) => {
    const candidate = data.find((c) => c.document_id === documentId);
    if (!candidate) return;
    const next = !candidate.favorite;
    // Optimistic update
    setData((prev) =>
      prev.map((c) => (c.document_id === documentId ? { ...c, favorite: next } : c))
    );
    try {
      await setCandidateFavorite(documentId, next);
      onFavoriteChange?.(documentId, next);
    } catch (cause) {
      // Revert on error
      setData((prev) =>
        prev.map((c) => (c.document_id === documentId ? { ...c, favorite: !next } : c))
      );
    }
  }, [data, onFavoriteChange]);

  React.useEffect(() => {
    if (archivedOnly && !canViewArchived) {
      router.replace("/dashboard");
      return;
    }
    // Only auto-load if no initial data provided
    if (!initialCandidates) {
      const controller = new AbortController();
      void load(controller.signal);
      return () => controller.abort();
    }
  }, [load, archivedOnly, canViewArchived, router, initialCandidates]);

  const table = useTable({
    features,
    data,
    columns,
    getRowId: (row: CandidateListItem) => row.id,
    meta: { onChanged: () => void load(), archivedOnly, toggleFavorite },
  });

  const rows = table.getRowModel().rows;
  const pageCount = Math.max(1, Math.ceil(total / PAGE_SIZE));

  if (archivedOnly && !canViewArchived) {
    return <p className="text-sm text-muted-foreground">Admins only. Redirecting.</p>;
  }

  return (
    <Card className="border-transparent bg-transparent shadow-none ring-0">
      <CardHeader>
        <CardTitle>
          {archivedOnly
            ? "Archived candidates"
            : favoritesOnly
              ? "Favorite candidates"
              : "Candidates"}
        </CardTitle>
        <CardDescription>
          {archivedOnly ? (
            t("tableDescArchived")
          ) : favoritesOnly ? (
            t("tableDescFav")
          ) : (
            t("tableDescAll")
          )}
        </CardDescription>
        <CardAction>
          <Button variant="outline" size="icon" onClick={() => void load()} disabled={loading} aria-label={t("refresh")}>
            <RefreshCwIcon />
          </Button>
        </CardAction>
      </CardHeader>
      <CardContent className="flex flex-col gap-4">
        <div className="flex flex-wrap items-center gap-2">
          <Input
            aria-label="Filter candidates"
            className="max-w-sm"
            placeholder="Filter by name or role..."
            value={filter}
            onChange={(event) => setFilter(event.target.value)}
          />
        </div>

        {error ? (
          <Alert variant="destructive">
            <AlertTitle>Could not load candidates</AlertTitle>
            <AlertDescription>{error}</AlertDescription>
          </Alert>
        ) : null}

        <div className="overflow-hidden rounded-md border">
          <Table className="table-fixed">
            <TableHeader>
              {table.getHeaderGroups().map((headerGroup) => (
                <TableRow key={headerGroup.id}>
                  {headerGroup.headers.map((header) => (
                    <TableHead key={header.id} style={{ width: COLUMN_WIDTHS[header.id] }}>
                      {header.isPlaceholder
                        ? null
                        : flexRender(header.column.columnDef.header, header.getContext())}
                    </TableHead>
                  ))}
                </TableRow>
              ))}
            </TableHeader>
            <TableBody>
              {loading ? (
                Array.from({ length: PAGE_SIZE }).map((_, i) => (
                  <TableRow key={`skeleton-${i}`}>
                    {table.getVisibleLeafColumns().map((column) => (
                      <TableCell key={column.id}>
                        <Skeleton className="h-5 w-full max-w-[180px]" />
                      </TableCell>
                    ))}
                  </TableRow>
                ))
              ) : rows.length ? (
                rows.map((row) => (
                  <TableRow key={row.id}>
                    {row.getVisibleCells().map((cell) => (
                      <TableCell
                        key={cell.id}
                        className="overflow-hidden text-ellipsis"
                        title={
                          cell.column.id === "role"
                            ? latestRole(row.original) === "—"
                              ? "No latest role"
                              : latestRole(row.original)
                            : undefined
                        }
                      >
                        {flexRender(cell.column.columnDef.cell, cell.getContext())}
                      </TableCell>
                    ))}
                  </TableRow>
                ))
              ) : (
                <TableRow>
                  <TableCell colSpan={table.getVisibleLeafColumns().length} className="h-24 text-center text-muted-foreground">
                    No candidates found.
                  </TableCell>
                </TableRow>
              )}
            </TableBody>
          </Table>
        </div>
        <div className="flex items-center justify-between gap-2">
          <div className="text-muted-foreground text-sm">
            Page {page} of {pageCount} · {total} row(s)
          </div>
          <div className="flex items-center gap-2">
            <Button variant="outline" size="sm" onClick={() => setPage((p) => p - 1)} disabled={page <= 1 || loading}>
              Previous
            </Button>
            <Button variant="outline" size="sm" onClick={() => setPage((p) => p + 1)} disabled={page >= pageCount || loading}>
              Next
            </Button>
          </div>
        </div>
      </CardContent>
    </Card>
  );
}
