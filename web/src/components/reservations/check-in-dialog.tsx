"use client";

import { useEffect, useState, useTransition } from "react";

import { checkInAction, loadCheckIn, type CheckInData, type CheckInLine } from "@/app/actions/reservations";
import { Dialog, FormError, inputClass, labelClass, primaryButton, secondaryButton } from "@/components/ui/dialog";
import { formatStay, nightsLabel, daysBetween } from "@/lib/dates";
import { ID_TYPE_LABELS, ID_TYPES, TEXT_MAX, type IdType, type RoomOption } from "@/lib/schemas";

const READY_STATES = new Set(["clean", "inspected"]);

function selectable(option: RoomOption): boolean {
  return option.free && !option.is_out_of_order && READY_STATES.has(option.housekeeping_state);
}

function why(option: RoomOption): string | null {
  if (!option.free) return "taken";
  if (option.is_out_of_order) return "out of order";
  if (!READY_STATES.has(option.housekeeping_state)) return option.housekeeping_state;
  return null;
}

/** The line's current room if it can be used, else the first ready room. */
function defaultRoom(line: CheckInLine): number | null {
  if (line.room && line.options.some((o) => o.id === line.room?.id && selectable(o))) return line.room.id;
  return line.options.find(selectable)?.id ?? null;
}

type Props = { reservationId: number; onClose: () => void };

/**
 * Check-in: assign rooms (clean or inspected only) and record the guest's registration.
 * The only screen that shows or edits guest ID data.
 */
export function CheckInDialog({ reservationId, onClose }: Props) {
  const [data, setData] = useState<CheckInData | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    loadCheckIn(reservationId).then((result) => {
      if (!active) return;
      if (result.ok) setData(result.data);
      else setLoadError(result.error);
    });
    return () => {
      active = false;
    };
  }, [reservationId]);

  return (
    <Dialog
      title="Check in"
      subtitle={data ? `${data.reservation.name} · ${data.reservation.guest}` : undefined}
      onClose={onClose}
      wide
    >
      {data ? (
        <CheckInForm data={data} onClose={onClose} />
      ) : loadError ? (
        <FormError message={loadError} />
      ) : (
        <div className="space-y-3" aria-busy="true" aria-label="Loading">
          <div className="h-11 animate-pulse rounded-lg bg-slate-100" />
          <div className="h-11 animate-pulse rounded-lg bg-slate-100" />
          <div className="h-11 animate-pulse rounded-lg bg-slate-100" />
        </div>
      )}
    </Dialog>
  );
}

function CheckInForm({ data, onClose }: { data: CheckInData; onClose: () => void }) {
  const { reservation, lines, registration, countries } = data;
  const [rooms, setRooms] = useState<Record<number, number | null>>(() =>
    Object.fromEntries(lines.map((line) => [line.id, defaultRoom(line)])),
  );
  const [nationalityId, setNationalityId] = useState<number | null>(registration.nationalityId ?? data.defaultCountryId);
  const [idType, setIdType] = useState<IdType | "">(registration.idType ?? "");
  const [idNumber, setIdNumber] = useState(registration.idNumber ?? "");
  const [error, setError] = useState<string | null>(null);
  const [pending, startTransition] = useTransition();

  const missingRoom = lines.some((line) => line.required && !rooms[line.id]);

  function submit(event: React.FormEvent) {
    event.preventDefault();
    setError(null);
    if (missingRoom) return setError("Choose a ready room for every room line.");
    if (!nationalityId || !idType || idNumber.trim().length < 3) {
      return setError("Nationality, ID type and ID number are required at check-in.");
    }
    const changed = lines
      .filter((line) => rooms[line.id] && rooms[line.id] !== line.room?.id)
      .map((line) => ({ line_id: line.id, room_id: rooms[line.id] as number }));
    startTransition(async () => {
      const result = await checkInAction(reservation.id, {
        rooms: changed,
        guest: { nationality_id: nationalityId, id_type: idType, id_number: idNumber.trim() },
      });
      if (result.ok) onClose();
      else setError(result.error);
    });
  }

  return (
    <form onSubmit={submit} className="space-y-6">
      <p className="text-sm text-slate-600">
        {formatStay(reservation.arrival, reservation.departure)} ·{" "}
        {nightsLabel(daysBetween(reservation.arrival, reservation.departure))} · {reservation.adults} adult
        {reservation.adults === 1 ? "" : "s"}
        {reservation.children ? `, ${reservation.children} child${reservation.children === 1 ? "" : "ren"}` : ""}
      </p>

      <fieldset className="space-y-3">
        <legend className="text-sm font-semibold text-slate-700">Rooms</legend>
        {lines.map((line) => (
          <div key={line.id}>
            <label htmlFor={`room-${line.id}`} className={labelClass}>
              {line.roomType}
              {lines.length > 1 ? (
                <span className="font-normal text-slate-500"> · {formatStay(line.dateFrom, line.dateTo)}</span>
              ) : null}
            </label>
            <select
              id={`room-${line.id}`}
              value={rooms[line.id] ?? ""}
              required={line.required}
              onChange={(event) => setRooms({ ...rooms, [line.id]: Number(event.target.value) || null })}
              className={inputClass}
            >
              <option value="">{line.options.some(selectable) ? "Choose a room" : "No ready room of this type"}</option>
              {line.options.map((option) => {
                const reason = why(option);
                return (
                  <option key={option.id} value={option.id} disabled={!selectable(option)}>
                    {option.number}
                    {option.floor ? ` · ${option.floor.name}` : ""}
                    {reason ? ` (${reason})` : option.housekeeping_state === "inspected" ? " · inspected" : " · clean"}
                  </option>
                );
              })}
            </select>
          </div>
        ))}
        <p className="text-xs text-slate-500">Only free rooms that are clean or inspected can be given to a guest.</p>
      </fieldset>

      <fieldset className="space-y-3">
        <legend className="text-sm font-semibold text-slate-700">Guest registration</legend>
        <div>
          <label htmlFor="nationality" className={labelClass}>
            Nationality
          </label>
          <select
            id="nationality"
            value={nationalityId ?? ""}
            required
            onChange={(event) => setNationalityId(Number(event.target.value) || null)}
            className={inputClass}
          >
            <option value="">Choose a country</option>
            {countries.map((country) => (
              <option key={country.id} value={country.id}>
                {country.name}
              </option>
            ))}
          </select>
        </div>
        <div className="grid gap-3 sm:grid-cols-2">
          <div>
            <label htmlFor="id-type" className={labelClass}>
              ID type
            </label>
            <select
              id="id-type"
              value={idType}
              required
              onChange={(event) => setIdType(event.target.value as IdType | "")}
              className={inputClass}
            >
              <option value="">Choose</option>
              {ID_TYPES.map((type) => (
                <option key={type} value={type}>
                  {ID_TYPE_LABELS[type]}
                </option>
              ))}
            </select>
          </div>
          <div>
            <label htmlFor="id-number" className={labelClass}>
              ID number
            </label>
            <input
              id="id-number"
              value={idNumber}
              required
              minLength={3}
              maxLength={TEXT_MAX}
              autoComplete="off"
              onChange={(event) => setIdNumber(event.target.value)}
              className={inputClass}
            />
          </div>
        </div>
      </fieldset>

      <FormError message={error} />

      <div className="flex flex-col-reverse gap-2 sm:flex-row sm:justify-end">
        <button type="button" onClick={onClose} className={secondaryButton}>
          Cancel
        </button>
        <button type="submit" disabled={pending} className={primaryButton}>
          {pending ? "Checking in…" : "Check in"}
        </button>
      </div>
    </form>
  );
}
