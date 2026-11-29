import { CandidateDetails } from "@/components/candidates/candidate-details";

export default async function Page({
  params,
}: {
  params: Promise<{ documentId: string }>;
}) {
  const { documentId } = await params;
  return (
    <div className="w-full px-6 pt-4 pb-10">
      <CandidateDetails documentId={documentId} />
    </div>
  );
}
