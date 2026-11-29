"use client";

import * as React from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import {
  columnVisibilityFeature,
  createColumnHelper,
  flexRender,
  tableFeatures,
  useTable,
} from "@tanstack/react-table";
import {
  BookmarkCheckIcon,
  BookmarkIcon,
  EyeIcon,
  FileTextIcon,
  MoreHorizontalIcon,
  PencilIcon,
  RefreshCwIcon,
  ScalingIcon,
  Trash2Icon,
  UserStarIcon,
} from "lucide-react";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { ButtonGroup } from "@/components/ui/button-group";
import { Card, CardAction, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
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
import type { CandidateListItem, CandidateProfile } from "@/lib/candidates";
import { getCandidateProfile, listCandidates, setCandidateFavorite } from "@/lib/documents";

const PAGE_SIZE = 5;
const COLUMN_WIDTHS: Record<string, string> = {
  full_name: "18%",
  location: "18%",
  role: "38%",
  extraction_model: "14%",
  profile: "12%",
};
const features = tableFeatures({ columnVisibilityFeature });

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

function ProfileDetails({ documentId }: { documentId: string }) {
  const [profile, setProfile] = React.useState<CandidateProfile | null>(null);
  const [error, setError] = React.useState<string | null>(null);
  const [loading, setLoading] = React.useState(true);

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

  return (
    <SheetContent className="overflow-y-auto">
      <SheetHeader className="flex-row items-start justify-between gap-2 space-y-0">
        <div>
          <SheetTitle>{profile?.full_name ?? "Candidate profile"}</SheetTitle>
        </div>
        <Button
          variant="ghost"
          size="icon-sm"
          nativeButton={false}
          className="-mt-1 mr-8"
          render={<Link href={`/candidates/${documentId}`} />}
          aria-label="Open candidate details"
          title="Open candidate details"
        >
          <ScalingIcon />
        </Button>
      </SheetHeader>
      <div className="flex flex-col gap-5 px-4 pb-6">
        {error ? (
          <Alert variant="destructive">
            <AlertTitle>Could not load profile</AlertTitle>
            <AlertDescription>{error}</AlertDescription>
          </Alert>
        ) : null}
        {loading ? <Skeleton className="h-40 w-full" /> : null}
        {profile ? (
          <>
            <section className="flex flex-col gap-1">
              <h3 className="text-xs font-semibold uppercase tracking-wide text-muted-foreground">Contact</h3>
              <p className="text-sm">{display(profile.contact.email)} · {place(profile.contact.location)}</p>
            </section>

            <section className="flex flex-col gap-2">
              <h3 className="text-xs font-semibold uppercase tracking-wide text-muted-foreground">Experience</h3>
              {profile.work_experience.length ? (
                profile.work_experience.map((job, index) => (
                  <div key={`${job.company ?? "job"}-${index}`} className="rounded-md border p-3">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="font-medium">{display(job.job_title)}</span>
                      <span className="text-muted-foreground">at {display(job.company)}</span>
                      {job.is_current ? <Badge variant="secondary">Current</Badge> : null}
                    </div>
                    <p className="text-muted-foreground mt-1 text-xs">
                      {[job.start_date, job.end_date ?? "Present"].filter(Boolean).join(" – ")} · {place(job.location)}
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
                <p className="text-muted-foreground text-sm">No experience extracted.</p>
              )}
            </section>

            <section className="flex flex-col gap-2">
              <h3 className="text-xs font-semibold uppercase tracking-wide text-muted-foreground">Skills</h3>
              <div className="flex flex-wrap gap-1">
                {profile.skills.length ? (
                  profile.skills.map((skill) => <Badge key={skill} variant="secondary">{skill}</Badge>)
                ) : (
                  <span className="text-muted-foreground text-sm">—</span>
                )}
              </div>
            </section>

            {profile.education.length ? (
              <section className="flex flex-col gap-1">
                <h3 className="text-xs font-semibold uppercase tracking-wide text-muted-foreground">Education</h3>
                {profile.education.map((entry, index) => (
                  <p key={`${entry.institution ?? "school"}-${index}`} className="text-sm">
                    {display(entry.degree)} · {display(entry.institution)}
                  </p>
                ))}
              </section>
            ) : null}

            {profile.certifications.length ? (
              <section className="flex flex-col gap-1">
                <h3 className="text-xs font-semibold uppercase tracking-wide text-muted-foreground">Certifications</h3>
                {profile.certifications.map((entry, index) => (
                  <p key={`${entry.name ?? "cert"}-${index}`} className="text-sm">{display(entry.name)}</p>
                ))}
              </section>
            ) : null}

            {profile.languages.length ? (
              <section className="flex flex-col gap-1">
                <h3 className="text-xs font-semibold uppercase tracking-wide text-muted-foreground">Languages</h3>
                {profile.languages.map((entry, index) => (
                  <p key={`${entry.language ?? "lang"}-${index}`} className="text-sm">
                    {display(entry.language)} · {display(entry.level)}
                  </p>
                ))}
              </section>
            ) : null}

            <section className="flex flex-col gap-1">
              <h3 className="text-xs font-semibold uppercase tracking-wide text-muted-foreground">Extraction</h3>
              <p className="text-sm">
                {display(profile.metadata.extraction_model)} · {display(profile.metadata.prompt_version)}
              </p>
              <p className="text-muted-foreground text-xs">
                source {display(profile.metadata.source_language)} / extracted {display(profile.metadata.extracted_language)} · {display(profile.metadata.schema_version)}
              </p>
            </section>
          </>
        ) : null}
      </div>
    </SheetContent>
  );
}

function CandidateActions({ documentId, favorite }: { documentId: string; favorite: boolean }) {
  const router = useRouter();
  const [open, setOpen] = React.useState(false);
  const [saved, setSaved] = React.useState(favorite);
  const [pending, setPending] = React.useState(false);
  const [error, setError] = React.useState<string | null>(null);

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

  return (
    <Sheet open={open} onOpenChange={setOpen}>
      <ButtonGroup aria-label="Candidate actions">
        <Button
          variant="outline"
          size="icon-sm"
          className="cursor-pointer"
          aria-label="View details"
          title="View details"
          onClick={() => setOpen(true)}
        >
          <EyeIcon />
        </Button>
        <DropdownMenu>
          <DropdownMenuTrigger
            render={
              <Button
                variant="outline"
                size="icon-sm"
                className="cursor-pointer"
                aria-label="More actions"
              />
            }
          >
            <MoreHorizontalIcon />
          </DropdownMenuTrigger>
          <DropdownMenuContent align="end" className="w-max min-w-max">
            <DropdownMenuGroup>
              <DropdownMenuItem onClick={() => router.push(`/candidates/${documentId}`)}>
                <FileTextIcon />
                Open details page
              </DropdownMenuItem>
              <DropdownMenuItem
                onClick={() => void toggleFavorite()}
                disabled={pending}
                aria-pressed={saved}
              >
                {saved ? <BookmarkCheckIcon /> : <BookmarkIcon />}
                {saved ? "Remove from favorites" : "Add to favorites"}
              </DropdownMenuItem>
              {error ? <DropdownMenuItem disabled>{error}</DropdownMenuItem> : null}
              <DropdownMenuItem disabled>
                <PencilIcon />
                Edit profile
              </DropdownMenuItem>
            </DropdownMenuGroup>
            <DropdownMenuSeparator />
            <DropdownMenuItem variant="destructive" disabled>
              <Trash2Icon />
              Delete profile
            </DropdownMenuItem>
          </DropdownMenuContent>
        </DropdownMenu>
      </ButtonGroup>
      <ProfileDetails documentId={documentId} />
    </Sheet>
  );
}

const columns = columnHelper.columns([
  columnHelper.accessor("full_name", {
    header: "Name",
    cell: ({ row }) => {
      const name = display(row.original.full_name);
      return (
        <span className="inline-flex items-center gap-1">
          {name === "—" ? (
            <span className="font-medium">{name}</span>
          ) : (
            <Link
              href={`/candidates/${row.original.document_id}`}
              className="font-medium underline-offset-4 hover:underline"
            >
              {name}
            </Link>
          )}
          {row.original.favorite ? (
            <UserStarIcon
              className="size-3.5 shrink-0 text-[#FFC85C]"
              role="img"
              aria-label="Favorite candidate"
            />
          ) : null}
        </span>
      );
    },
  }),
  columnHelper.accessor("location", {
    header: "Location",
    enableHiding: false,
    cell: (info) => display(info.getValue()),
  }),
  columnHelper.display({
    id: "role",
    header: "Latest role",
    cell: ({ row }) => latestRole(row.original),
  }),
  columnHelper.accessor("extraction_model", {
    header: "Extraction",
    enableHiding: false,
    cell: (info) => display(info.getValue()),
  }),
  columnHelper.display({
    id: "profile",
    header: "Actions",
    cell: ({ row }) => (
      <CandidateActions
        documentId={row.original.document_id}
        favorite={row.original.favorite ?? false}
      />
    ),
  }),
]);

export function CandidatesTable({ favoritesOnly = false }: { favoritesOnly?: boolean }) {
  const [data, setData] = React.useState<CandidateListItem[]>([]);
  const [total, setTotal] = React.useState(0);
  const [error, setError] = React.useState<string | null>(null);
  const [loading, setLoading] = React.useState(true);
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
      setLoading(true);
      setError(null);
      try {
        const res = await listCandidates({
          q: query,
          favorite: favoritesOnly ? true : undefined,
          page,
          pageSize: PAGE_SIZE,
          signal,
        });
        setData(res.items);
        setTotal(res.total);
      } catch (cause) {
        if (signal?.aborted) return;
        setError(cause instanceof Error ? cause.message : "Failed to load candidates");
      } finally {
        if (!signal?.aborted) setLoading(false);
      }
    },
    [query, page, favoritesOnly],
  );

  React.useEffect(() => {
    const controller = new AbortController();
    void load(controller.signal);
    return () => controller.abort();
  }, [load]);

  const table = useTable({
    features,
    data,
    columns,
    getRowId: (row: CandidateListItem) => row.id,
  });

  const rows = table.getRowModel().rows;
  const pageCount = Math.max(1, Math.ceil(total / PAGE_SIZE));

  return (
    <Card className="border-transparent bg-transparent shadow-none ring-0">
      <CardHeader>
        <CardTitle>{favoritesOnly ? "Favorite candidates" : "Candidates"}</CardTitle>
        <CardDescription>
          {favoritesOnly ? (
            "Candidates marked as favorites in the candidates collection."
          ) : (
            <>
              Extracted candidates from <code>candidates</code>; open a profile for the normalized{" "}
              <code>candidate_profiles</code> view.
            </>
          )}
        </CardDescription>
        <CardAction>
          <Button variant="outline" size="sm" onClick={() => void load()} disabled={loading}>
            <RefreshCwIcon data-icon="inline-start" />
            Refresh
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
                        title={cell.column.id === "role" ? latestRole(row.original) : undefined}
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
