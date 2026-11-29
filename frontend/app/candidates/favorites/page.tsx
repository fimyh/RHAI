import { CandidatesTable } from "@/components/candidates/candidates-table";

export default function Page() {
  return (
    <div className="flex w-full px-6 pt-4 pb-10">
      <CandidatesTable favoritesOnly />
    </div>
  );
}
