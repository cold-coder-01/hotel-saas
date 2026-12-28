import { Suspense } from "react";

import { ListSkeleton, NoProperty } from "@/components/reservations/empty-state";
import { requireManager } from "@/lib/auth";
import { currentProperty } from "@/lib/current-property";
import { getMasterFolios } from "@/lib/hotel-api";

import { MasterFolios } from "./master-folios";

export const metadata = { title: "Master folios" };

export default function FoliosPage({ searchParams }: PageProps<"/folios">) {
  return (
    <div className="mx-auto max-w-5xl space-y-4 px-4 py-5 sm:px-6 sm:py-8">
      <Suspense fallback={<ListSkeleton rows={4} />}>
        <Folios searchParams={searchParams} />
      </Suspense>
    </div>
  );
}

async function Folios({ searchParams }: { searchParams: PageProps<"/folios">["searchParams"] }) {
  await requireManager();
  const params = await searchParams;
  const { property } = await currentProperty(params.property);
  if (!property) return <NoProperty />;
  const folios = await getMasterFolios(property.id);

  return (
    <div className="space-y-4">
      <div>
        <h1 className="text-2xl font-semibold text-slate-900">Master folios</h1>
        <p className="text-sm text-slate-500">
          {property.name} · group and company accounts. Route a stay&apos;s room nights here from its reservation page;
          invoice the folio when the group has left.
        </p>
      </div>
      <MasterFolios propertyId={property.id} folios={folios} />
    </div>
  );
}
