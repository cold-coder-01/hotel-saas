// Reservations against a seeded tenant (scripts/seed_demo_hotel.py):
//   Front Desk: front desk tabs, tape chart, list, detail; book with a deposit -> check in -> move room -> minibar
//               charge -> part payment -> check-out refused -> pay the rest -> check out -> invoice PDF;
//               a future booking: assign a room, change dates both ways (repricing rule), move from a later night.
//   Owner:      out-of-order planning screen (create, edit, conflict with a booking, delete).
//   Housekeeping: occupancy on /rooms without guest data; reservation and planning screens and actions refused.
// Leaves one checked-out stay tonight and two cancelled reservations behind (re-seed to reset).
import { addDays, isNotFound, pageError, roomTiles, streamedRedirect } from "./lib.mjs";

export const name = "reservations";

const READY = new Set(["clean", "inspected"]);

export async function run(t) {
  const { users } = t.cfg;
  const fdToken = await t.odooLogin(users.frontDesk);
  const api = (path, init = {}) => t.odoo(path, { token: fdToken, ...init });
  const property = (await api("/properties")).data.properties[0];
  const today = property.business_date;
  const reservation = async (id) => (await api(`/reservations/${id}`)).data.reservation;

  const seeded = (await api(`/reservations?property_id=${property.id}&limit=200`)).data.reservations.filter((r) => r.name);
  const inHouse = seeded.filter((r) => r.state === "checked_in");
  const staying = inHouse.find((r) => r.departure_date > today);
  t.check("seed: guests in house, one staying tonight", inHouse.length >= 2 && Boolean(staying), `${inHouse.length} in house`);
  if (!staying) return;
  const roomsToRestore = new Map(); // room id -> housekeeping state

  try {
    // --- Front Desk: screens -------------------------------------------------------------------
    console.log(`\n== Front desk (${users.frontDesk.login})`);
    const { cookie } = await t.signIn(users.frontDesk);

    const desk = (await t.page("/front-desk", cookie)).html;
    t.check("/front-desk renders", !pageError(desk), pageError(desk));
    const arriving = seeded.filter((r) => r.state === "confirmed" && r.arrival_date <= today && r.departure_date > today);
    t.check("arrivals tab lists today's arrivals", ["Arrivals", "In house", "Departures"].every((s) => desk.includes(s)) &&
      arriving.every((r) => desk.includes(r.guest.name)), `${arriving.length} arrivals`);
    const inHouseHtml = (await t.page("/front-desk?tab=in_house", cookie)).html;
    t.check("in-house tab lists guests with Check out", inHouse.every((r) => inHouseHtml.includes(r.guest.name)) && inHouseHtml.includes(">Check out<"));
    t.check("departures tab shows Due out", (await t.page("/front-desk?tab=departures", cookie)).html.includes("Due out"));

    const tape = (await t.page("/tape-chart", cookie)).html;
    t.check("/tape-chart: 20 rooms × 14 days, stays and the out-of-order block",
      !pageError(tape) && (tape.match(/aria-label="Book /g) ?? []).length === 20 * 14 &&
        // Nights are drawn from the business date: a guest due out today has no night in view.
        inHouse.filter((r) => r.departure_date > today).every((r) => tape.includes(r.guest.name)) &&
        tape.includes("Out of order · "), pageError(tape));
    t.check("/tape-chart ignores a far-away ?from", (await t.page("/tape-chart?from=2099-01-01", cookie)).html.includes(">Today<"));

    const list = (await t.page("/reservations", cookie)).html;
    t.check("/reservations lists the seed", !pageError(list) && seeded.every((r) => list.includes(r.name)), pageError(list));
    const drafts = (await t.page("/reservations?state=draft", cookie)).html;
    t.check("/reservations?state=draft filters", seeded.filter((r) => r.state !== "draft").every((r) => !drafts.includes(`>${r.name}<`)) &&
      seeded.filter((r) => r.state === "draft").every((r) => drafts.includes(r.name)));
    const detail = (await t.page(`/reservations/${staying.id}`, cookie)).html;
    t.check("/reservations/<id> renders with Change dates and Move", !pageError(detail) && detail.includes("Nightly prices") &&
      detail.includes(">Change dates<") && detail.includes(">Move<"), pageError(detail));
    t.check("/reservations/999999 is not found", isNotFound((await t.page("/reservations/999999", cookie)).html));
    const form = (await t.page("/reservations/new", cookie)).html;
    t.check("/reservations/new has no ID fields", !pageError(form) && !/ID number|id-number|id_type/.test(form));
    const blocksPage = (await t.page("/room-blocks", cookie)).html;
    t.check("/room-blocks sends Front Desk to /front-desk", streamedRedirect(blocksPage).includes("/front-desk"));
    t.check("/folios (master folios) sends Front Desk to /front-desk", streamedRedirect((await t.page("/folios", cookie)).html).includes("/front-desk"));

    const guests = await t.action(cookie, "/reservations/new", "findGuests", [inHouse[0].guest.name.slice(0, 5)]);
    t.check("findGuests returns contact data only", guests.value?.ok === true && guests.value.data.length > 0 &&
      guests.value.data.every((g) => !("id_type" in g) && !("nationality" in g)));

    // --- Front Desk: book tonight -> check in -> move -> check out -----------------------------
    const tonight = (await api(`/availability?property_id=${property.id}&date_from=${today}&date_to=${addDays(today, 1)}`)).data;
    const type = tonight.room_types.filter((rt) => rt.available >= 2 && rt.total_price !== null).sort((a, b) => b.available - a.available)[0];
    if (!t.check("a room type has 2+ rooms left tonight", Boolean(type), "re-seed the tenant (each run keeps one room tonight)")) return;
    const plan = tonight.rate_plan;
    const book = (args) => t.action(cookie, "/reservations/new", "createReservationAction", [{
      property_id: property.id, adults: 1, children: 0, rate_plan_id: plan.id, source: "walk_in",
      rooms: [{ room_type_id: type.id, quantity: 1 }], external_ref: "SMOKE", notes: "", confirm: true, ...args,
    }]);
    const deposit = 500;
    const created = await book({
      arrival_date: today, departure_date: addDays(today, 1),
      guest: { name: "Smoke Test Guest", phone: "+251900000099", email: "" },
      deposit: { method: "telebirr", amount: deposit, reference: "SMOKE-TB-1" },
    });
    const stayId = Number(created.redirect?.match(/\/reservations\/(\d+)/)?.[1]);
    if (!t.check("createReservationAction books and opens the reservation", Boolean(stayId), created.redirect ?? created.text.slice(0, 200))) return;
    t.check("the deposit was taken (no failure notice)", !created.redirect.includes("deposit=failed"), created.redirect);
    const stay = await reservation(stayId);
    t.check("Odoo: confirmed at tonight's price", stay.state === "confirmed" && stay.amount_total === type.total_price,
      `${stay.state} ${stay.amount_total} vs ${type.total_price}`);
    const folios = async () => (await api(`/reservations/${stayId}/folios`)).data;
    const booked = await folios();
    t.check("Odoo: a folio billed to the guest, deposit by Telebirr, tonight not posted yet",
      booked.folios.length === 1 && booked.folios[0].bill_to.name === "Smoke Test Guest" && booked.folios[0].paid === deposit &&
        booked.folios[0].payments[0]?.method === "telebirr" && booked.pending_nights.length === 1,
      JSON.stringify(booked.folios[0]?.payments));
    const folioId = booked.folios[0]?.id;
    const zeroNights = await book({ arrival_date: today, departure_date: today, guest: { name: "X Y" } });
    t.check("a zero-night stay is refused", zeroNights.value?.ok === false && /night/.test(zeroNights.value.error));

    const load = await t.action(cookie, "/front-desk", "loadCheckIn", [stayId]);
    const data = load.value?.data;
    t.check("loadCheckIn: rooms, countries, missing registration", load.value?.ok === true && data.lines.length === 1 &&
      data.countries.length > 100 && data.registration.missing.includes("ID number"), load.value?.error);
    const ready = data.lines[0].options.filter((o) => o.free && !o.is_out_of_order && READY.has(o.housekeeping_state));
    const dirty = data.lines[0].options.find((o) => o.free && !o.is_out_of_order && o.housekeeping_state === "dirty");
    const lineId = data.lines[0].id;
    const registration = { nationality_id: data.defaultCountryId, id_type: "fayda", id_number: `SMOKE-${Date.now()}` };
    t.watchIdNumber(registration.id_number);
    if (dirty) {
      const refused = await t.action(cookie, "/front-desk", "checkInAction", [stayId, { rooms: [{ line_id: lineId, room_id: dirty.id }], guest: registration }]);
      t.check("check-in refuses a dirty room", refused.value?.ok === false, refused.value?.error);
    }
    const noRegistration = await t.action(cookie, "/front-desk", "checkInAction", [stayId, { rooms: [{ line_id: lineId, room_id: ready[0].id }], guest: {} }]);
    t.check("check-in requires the registration", noRegistration.value?.ok === false);
    for (const room of ready.slice(0, 2)) roomsToRestore.set(room.id, room.housekeeping_state);
    const checkIn = await t.action(cookie, "/front-desk", "checkInAction", [stayId, { rooms: [{ line_id: lineId, room_id: ready[0].id }], guest: registration }]);
    t.check(`checkInAction into room ${ready[0].number}`, checkIn.value?.ok === true, checkIn.value?.error);
    const checkedIn = await reservation(stayId);
    t.check("Odoo: checked in, registration saved", checkedIn.state === "checked_in" && checkedIn.guest.id_number === registration.id_number &&
      checkedIn.guest.nationality?.code === "ET");
    t.check("in-house list and detail page show the guest, not the ID number",
      (await t.page("/front-desk?tab=in_house", cookie)).html.includes("Smoke Test Guest") &&
        (await t.page(`/reservations/${stayId}`, cookie)).html.includes(">Check out<"));

    // Move the in-house guest tonight: only ready rooms; the room they leave becomes dirty.
    if (ready[1]) {
      const options = await t.action(cookie, `/reservations/${stayId}`, "loadMoveOptions", [stayId, lineId, today]);
      t.check("loadMoveOptions lists free rooms of the type", options.value?.ok === true &&
        options.value.data.some((o) => o.id === ready[1].id && o.free), options.value?.error);
      const move = await t.action(cookie, `/reservations/${stayId}`, "moveRoomAction", [stayId, { line_id: lineId, room_id: ready[1].id, date: today }]);
      t.check(`moveRoomAction ${ready[0].number} -> ${ready[1].number}`, move.value?.ok === true, move.value?.error);
      const moved = await reservation(stayId);
      const rooms = (await api(`/rooms?property_id=${property.id}`)).data.rooms;
      t.check("Odoo: guest in the new room at the same price, old room dirty",
        moved.rooms.join() === ready[1].number && moved.amount_total === stay.amount_total &&
          rooms.find((r) => r.id === ready[0].id).housekeeping_state === "dirty");
    }

    // Folio: a minibar charge, a part payment, check-out refused until the rest is paid.
    const detailHtml = (await t.page(`/reservations/${stayId}`, cookie)).html;
    t.check("detail page shows the folio with its deposit", detailHtml.includes("Folios") && detailHtml.includes("SMOKE-TB-1") &&
      detailHtml.includes("not yet posted"), pageError(detailHtml));
    const loaded = await t.action(cookie, `/reservations/${stayId}`, "loadFolios", [stayId]);
    const minibar = loaded.value?.data?.services.find((s) => s.type === "minibar");
    t.check("loadFolios: folios, payment methods and services", loaded.value?.ok === true && Boolean(minibar) &&
      loaded.value.data.paymentMethods.map((m) => m.code).join() === "cash,telebirr,cbe_birr,card,bank_transfer", loaded.value?.error);
    const charge = await t.action(cookie, `/reservations/${stayId}`, "addChargeAction", [folioId, { product_id: minibar?.id, price_unit: 200, quantity: 1 }]);
    const charged = (await folios()).folios[0];
    t.check("addChargeAction: minibar 200 + 10% service charge + 15% VAT = 253", charge.value?.ok === true &&
      charged.lines.some((l) => l.kind === "service" && l.total === 253), charge.value?.error);
    const noReference = await t.action(cookie, `/reservations/${stayId}`, "takePaymentAction", [folioId, { method: "card", amount: 100 }]);
    t.check("a card payment needs a reference", noReference.value?.ok === false && /reference/i.test(noReference.value.error));
    const part = await t.action(cookie, `/reservations/${stayId}`, "takePaymentAction", [folioId, { method: "cash", amount: 100 }]);
    t.check("takePaymentAction: part payment in cash", part.value?.ok === true, part.value?.error);
    const voidByDesk = await t.action(cookie, `/reservations/${stayId}`, "voidAction", [charged.lines[0]?.id ?? 1, "Smoke"]);
    t.check("voidAction refused for Front Desk", voidByDesk.value?.ok === false && /manager/i.test(voidByDesk.value.error));
    const due = (await folios()).folios[0].balance_due;
    t.check("balance due = tonight + minibar - deposit - part payment",
      Math.abs(due - (type.total_price + 253 - deposit - 100)) < 0.01, `${due}`);
    const refused = await t.action(cookie, "/front-desk", "checkOutAction", [stayId]);
    t.check("check-out refused while the folio has a balance", refused.value?.ok === false &&
      refused.value.error.includes(due.toLocaleString("en-US", { minimumFractionDigits: 2 })), refused.value?.error);
    t.check("Odoo: still checked in", (await reservation(stayId)).state === "checked_in");
    const rest = await t.action(cookie, "/front-desk", "takePaymentAction", [folioId, { method: "cbe_birr", amount: due, reference: "SMOKE-CBE-1" }]);
    t.check("takePaymentAction: the rest by CBE Birr", rest.value?.ok === true, rest.value?.error);

    const checkOut = await t.action(cookie, "/front-desk", "checkOutAction", [stayId]);
    t.check("checkOutAction", checkOut.value?.ok === true, checkOut.value?.error);
    t.check("Odoo: checked out", (await reservation(stayId)).state === "checked_out");
    const settled = (await folios()).folios[0];
    t.check("Odoo: folio invoiced, nothing left to pay", settled.state === "invoiced" && Boolean(settled.invoice?.name) &&
      settled.balance === 0 && settled.lines.filter((l) => l.kind === "room").length === 1, JSON.stringify(settled.invoice));
    const pdf = await t.page(`/folios/${folioId}/invoice`, cookie);
    t.check("invoice PDF streams through Next.js", pdf.status === 200 && pdf.html.startsWith("%PDF"), `${pdf.status} ${pdf.html.slice(0, 40)}`);
    const twice = await t.action(cookie, "/front-desk", "checkOutAction", [stayId]);
    t.check("a second check-out is refused with Odoo's message", twice.value?.ok === false && Boolean(twice.value.error));

    // --- Front Desk: a future booking — assign, change dates both ways, move from a later night ---
    const arrival = addDays(today, 30);
    const later = await book({ arrival_date: arrival, departure_date: addDays(arrival, 2), guest_id: stay.guest.id });
    const futureId = Number(later.redirect?.match(/\/reservations\/(\d+)/)?.[1]);
    if (t.check("future booking created", Boolean(futureId), later.text.slice(0, 200))) {
      const before = await reservation(futureId);
      const priceOf = (r) => new Map(r.nights_detail.map((n) => [n.date, n.price]));
      const confirmed = priceOf(before);

      const longer = await t.action(cookie, `/reservations/${futureId}`, "previewStayDatesAction", [futureId, arrival, addDays(arrival, 3)]);
      const nights = longer.value?.data?.nights ?? [];
      t.check("preview of one more night: 2 kept at their price, 1 added", longer.value?.ok === true && nights.length === 3 &&
        nights.filter((n) => n.kind === "kept").every((n) => n.price === confirmed.get(n.date)) &&
        nights.filter((n) => n.kind === "added").map((n) => n.date).join() === addDays(arrival, 2), longer.value?.error);
      const extend = await t.action(cookie, `/reservations/${futureId}`, "changeStayDatesAction", [futureId, arrival, addDays(arrival, 3)]);
      const extended = await reservation(futureId);
      const added = nights.find((n) => n.kind === "added");
      t.check("changeStayDatesAction extends: kept prices unchanged, new night at the previewed rate",
        extend.value?.ok === true && extended.nights_detail.length === 3 &&
          [...confirmed].every(([date, price]) => priceOf(extended).get(date) === price) &&
          priceOf(extended).get(added?.date) === added?.price, extend.value?.error);

      const shorter = await t.action(cookie, `/reservations/${futureId}`, "previewStayDatesAction", [futureId, addDays(arrival, 1), addDays(arrival, 3)]);
      t.check("preview of a later arrival: first night removed, the rest kept", shorter.value?.ok === true &&
        shorter.value.data.removed.map((n) => n.date).join() === arrival &&
        shorter.value.data.nights.every((n) => n.kind === "kept"), shorter.value?.error);
      const shrink = await t.action(cookie, `/reservations/${futureId}`, "changeStayDatesAction", [futureId, addDays(arrival, 1), addDays(arrival, 3)]);
      const shrunk = await reservation(futureId);
      t.check("changeStayDatesAction shrinks: removed night gone, others keep their price",
        shrink.value?.ok === true && shrunk.arrival_date === addDays(arrival, 1) && shrunk.nights_detail.length === 2 &&
          shrunk.nights_detail.every((n) => n.price === priceOf(extended).get(n.date)), shrink.value?.error);
      const backwards = await t.action(cookie, `/reservations/${futureId}`, "changeStayDatesAction", [futureId, addDays(arrival, 3), addDays(arrival, 1)]);
      t.check("departure before arrival is refused", backwards.value?.ok === false);

      // Assign a room from the first night, then move the second night to another room.
      const line = shrunk.lines[0];
      const options = await t.action(cookie, `/reservations/${futureId}`, "loadMoveOptions", [futureId, line.id, line.date_from]);
      const free = (options.value?.data ?? []).filter((o) => o.free && !o.is_out_of_order);
      if (t.check("two free rooms for the future stay", free.length >= 2, options.value?.error)) {
        const assign = await t.action(cookie, `/reservations/${futureId}`, "moveRoomAction", [futureId, { line_id: line.id, room_id: free[0].id, date: line.date_from }]);
        const split = await t.action(cookie, `/reservations/${futureId}`, "moveRoomAction", [futureId, { line_id: line.id, room_id: free[1].id, date: addDays(line.date_from, 1) }]);
        const after = await reservation(futureId);
        t.check("assign, then move from the second night: two lines, prices kept",
          assign.value?.ok === true && split.value?.ok === true && after.lines.length === 2 &&
            after.lines.map((l) => `${l.room?.number}:${l.date_from}`).sort().join() ===
              [`${free[0].number}:${line.date_from}`, `${free[1].number}:${addDays(line.date_from, 1)}`].sort().join() &&
            after.amount_total === shrunk.amount_total, split.value?.error ?? assign.value?.error);

        // --- Owner: out-of-order planning, including a clash with this booking ---------------
        await blocksAsOwner(t, { property, today, clash: { room: free[0], date: line.date_from } });
      }
      const cancel = await t.action(cookie, `/reservations/${futureId}`, "changeReservationState", [futureId, "cancel", "Smoke test"]);
      const cancelled = await reservation(futureId);
      t.check("changeReservationState cancels with a reason", cancel.value?.ok === true && cancelled.state === "cancelled" &&
        cancelled.cancel_reason === "Smoke test");
    }

    // --- Housekeeping ------------------------------------------------------------------------
    console.log(`\n== Housekeeping (${users.housekeeping.login})`);
    const hk = await t.signIn(users.housekeeping);
    const roomsHtml = (await t.page("/rooms", hk.cookie)).html;
    const tiles = roomTiles(roomsHtml);
    const occupancy = new Map((await api(`/rooms?property_id=${property.id}`)).data.rooms.map((r) => [r.number, r.occupancy]));
    const label = { vacant: "Vacant", arriving: "Arriving", occupied: "Occupied", departing: "Due out" };
    t.check("/rooms tiles show occupancy to Housekeeping", tiles.length === 20 &&
      tiles.every((tile) => tile.occupancy === label[occupancy.get(tile.number)]) && tiles.some((tile) => tile.occupancy === "Occupied"),
      tiles.map((tile) => `${tile.number}:${tile.occupancy}`).join(" "));
    t.check("/rooms shows Housekeeping no guest names or reservation numbers",
      !seeded.some((r) => roomsHtml.includes(r.guest.name)) && !roomsHtml.includes("RES/") && !roomsHtml.includes("Smoke Test Guest"));
    for (const path of ["/front-desk", "/tape-chart", "/reservations", "/reservations/new", `/reservations/${inHouse[0].id}`, "/room-blocks", "/folios"]) {
      const html = (await t.page(path, hk.cookie)).html;
      t.check(`${path} sends Housekeeping to /rooms`, streamedRedirect(html).includes("/rooms") && !seeded.some((r) => html.includes(r.guest.name)));
    }
    const refusals = [
      ["loadCheckIn", "/front-desk", [inHouse[0].id]],
      ["findGuests", "/reservations/new", [inHouse[0].guest.name.slice(0, 5)]],
      ["checkOutAction", "/front-desk", [inHouse[0].id]],
      ["changeStayDatesAction", "/front-desk", [inHouse[0].id, inHouse[0].arrival_date, addDays(inHouse[0].departure_date, 1)]],
      ["moveRoomAction", "/front-desk", [inHouse[0].id, { line_id: 1, room_id: 1, date: today }]],
      ["createRoomBlockAction", "/rooms", [{ room_id: 1, date_from: addDays(today, 90), date_to: addDays(today, 91), reason: "x" }]],
      ["loadFolios", "/front-desk", [inHouse[0].id]],
      ["takePaymentAction", "/front-desk", [1, { method: "cash", amount: 1 }]],
      ["addChargeAction", "/front-desk", [1, { product_id: 1, price_unit: 1, quantity: 1 }]],
    ];
    for (const [actionName, path, args] of refusals) {
      const res = await t.action(hk.cookie, path, actionName, args);
      t.check(`${actionName} refused for Housekeeping`, res.value?.ok === false, res.value?.error);
    }
    t.check("the in-house guest is still checked in", (await reservation(inHouse[0].id)).state === "checked_in");
  } finally {
    for (const [id, state] of roomsToRestore) await api(`/rooms/${id}`, { method: "PATCH", body: { housekeeping_state: state } });
  }
}

/** Owner: the planning screen and its actions; Front Desk can't use the actions. */
async function blocksAsOwner(t, { property, today, clash }) {
  console.log(`\n== Owner: out of order (${t.cfg.users.admin.login})`);
  const ownerToken = await t.odooLogin(t.cfg.users.admin);
  const { cookie } = await t.signIn(t.cfg.users.admin);
  const page = (await t.page("/room-blocks", cookie)).html;
  t.check("/room-blocks lists the current block", !pageError(page) && page.includes("AC unit under repair") && page.includes("Out of order now"), pageError(page));

  const blocks = async () => (await t.odoo(`/room-blocks?property_id=${property.id}&date_from=${today}`, { token: ownerToken })).data.blocks;
  const start = addDays(today, 60);
  const room = clash.room;
  const create = await t.action(cookie, "/room-blocks", "createRoomBlockAction", [{ room_id: room.id, date_from: start, date_to: addDays(start, 2), reason: "Smoke repaint" }]);
  const block = (await blocks()).find((b) => b.reason === "Smoke repaint");
  t.check("createRoomBlockAction plans a block", create.value?.ok === true && block?.date_to === addDays(start, 2), create.value?.error);
  if (!block) return;
  const edit = await t.action(cookie, "/room-blocks", "updateRoomBlockAction", [block.id, { date_to: addDays(start, 3), reason: "Smoke repaint, 2 coats" }]);
  const edited = (await blocks()).find((b) => b.id === block.id);
  t.check("updateRoomBlockAction changes end and reason", edit.value?.ok === true && edited?.date_to === addDays(start, 3) &&
    edited.reason === "Smoke repaint, 2 coats", edit.value?.error);
  const overBooking = await t.action(cookie, "/room-blocks", "createRoomBlockAction", [{ room_id: room.id, date_from: clash.date, date_to: addDays(clash.date, 1), reason: "Clash" }]);
  t.check("a block over a booked night is refused with Odoo's message", overBooking.value?.ok === false && Boolean(overBooking.value.error), overBooking.value?.error);
  const remove = await t.action(cookie, "/room-blocks", "updateRoomBlockAction", [block.id, { date_to: block.date_from }]);
  t.check("ending a planned block on its first day deletes it", remove.value?.ok === true && !(await blocks()).some((b) => b.id === block.id), remove.value?.error);

  const frontDesk = await t.signIn(t.cfg.users.frontDesk);
  const denied = await t.action(frontDesk.cookie, "/front-desk", "createRoomBlockAction", [{ room_id: room.id, date_from: start, date_to: addDays(start, 1), reason: "x" }]);
  t.check("createRoomBlockAction refused for Front Desk", denied.value?.ok === false && /manager/i.test(denied.value.error), denied.value?.error);
}
