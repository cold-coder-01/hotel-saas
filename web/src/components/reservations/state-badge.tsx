import { STATE_LABELS, type ReservationState } from "@/lib/schemas";

export const STATE_STYLES: Record<ReservationState, string> = {
  draft: "border-slate-300 bg-white text-slate-600 border-dashed",
  confirmed: "border-sky-300 bg-sky-50 text-sky-800",
  checked_in: "border-teal-300 bg-teal-50 text-teal-800",
  checked_out: "border-slate-300 bg-slate-100 text-slate-600",
  cancelled: "border-rose-200 bg-rose-50 text-rose-700",
  no_show: "border-amber-300 bg-amber-50 text-amber-800",
};

export function StateBadge({ state }: { state: ReservationState }) {
  return (
    <span className={`inline-flex items-center rounded-full border px-2 py-0.5 text-xs font-medium ${STATE_STYLES[state]}`}>
      {STATE_LABELS[state]}
    </span>
  );
}
