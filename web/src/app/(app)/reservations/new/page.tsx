import Link from "next/link";
import { Suspense } from "react";

import { ChevronLeftIcon } from "@/components/icons";
import { EmptyState, ListSkeleton, NoProperty } from "@/components/reservations/empty-state";
import { requireFrontDesk } from "@/lib/auth";
import { currentProperty } from "@/lib/current-property";
import { addDays, isIsoDate } from "@/lib/dates";
import { getPaymentMethods, getRatePlans } from "@/lib/hotel-api";

import { BookingForm } from "./booking-form";

export const metadata = { title: "New reservation" };

export default function NewReservationPage({ searchParams }: PageProps<"/reservations/new">) {
  return (
    <div className="mx-auto max-w-4xl space-y-4 px-4 py-5 sm:px-6 sm:py-8">
      <Link href="/reservations" className="inline-flex items-center gap-1 text-sm text-slate-500 hover:text-slate-900">
        <ChevronLeftIcon className="h-4 w-4" /> Reservations
      </Link>
      <h1 className="text-2xl font-semibold text-slate-900">New reservation</h1>
      <Suspense fallback={<ListSkeleton rows={4} />}>
        <NewReservation searchParams={searchParams} />
      </Suspense>
    </div>
  );
}

async function NewReservation({ searchParams }: { searchParams: PageProps<"/reservations/new">["searchParams"] }) {
  await requireFrontDesk();
  const params = await searchParams;
  const { property } = await currentProperty(params.property);
  if (!property) return <NoProperty />;
  const [ratePlans, paymentMethods] = await Promise.all([getRatePlans(property.id), getPaymentMethods()]);
  if (ratePlans.length === 0) {
    return <EmptyState>No rate plan is set up. Add one in the Odoo back office under Hotel → Configuration.</EmptyState>;
  }
  const today = property.business_date;
  // Pre-filled from the tape chart (?arrival=YYYY-MM-DD&room_type=<id>); past dates fall back to today.
  const wanted = Array.isArray(params.arrival) ? params.arrival[0] : params.arrival;
  const arrival = isIsoDate(wanted) && wanted >= today ? wanted : today;
  const roomType = Number(Array.isArray(params.room_type) ? params.room_type[0] : params.room_type) || undefined;

  return (
    <BookingForm
      propertyId={property.id}
      currency={property.currency}
      businessDate={today}
      initialArrival={arrival}
      initialDeparture={addDays(arrival, 1)}
      initialRoomType={roomType}
      paymentMethods={paymentMethods}
      ratePlans={ratePlans.map(({ id, code, name, vat_included }) => ({ id, code, name, vat_included }))}
    />
  );
}
