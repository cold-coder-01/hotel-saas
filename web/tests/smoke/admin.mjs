// The hotel admin (Owner): room map filters, the room Server Action and its validation, sign-in rules.
import { pageError, roomTiles } from "./lib.mjs";

export const name = "admin";

export async function run(t) {
  const credentials = t.cfg.users.admin;
  console.log(`\n== Admin (${credentials.login})`);
  const token = await t.odooLogin(credentials);
  const session = await t.signIn(credentials);
  t.check("sign in, lands on /dashboard", Boolean(session.cookie) && session.location?.endsWith("/dashboard"), session.location);
  const cookie = session.cookie;

  const properties = await t.odoo("/properties", { token });
  t.check("GET /properties", properties.status === 200 && properties.data.properties.length === 1, properties.data?.properties?.[0]?.name);
  const property = properties.data.properties[0];
  t.check("property has a business date", /^\d{4}-\d{2}-\d{2}$/.test(property.business_date ?? ""), property.business_date);
  const all = await t.odoo(`/rooms?property_id=${property.id}`, { token });
  t.check("GET /rooms", all.status === 200 && all.data.rooms.length === 20, JSON.stringify(all.data.counts));
  const room = all.data.rooms.find((r) => r.number === "101");
  t.check("room payload has last_changed_* and occupancy",
    Boolean(room.last_changed_by && room.last_changed_at?.endsWith("+03:00") && room.occupancy), `${room.last_changed_by}, ${room.occupancy}`);

  const { status, html } = await t.page("/rooms", cookie);
  const tiles = roomTiles(html);
  t.check("/rooms renders 20 tiles", status === 200 && tiles.length === 20 && !pageError(html), `status ${status}, tiles ${tiles.length}`);
  t.check("/rooms shows floors", ["Floor 1", "Floor 2", "Floor 3"].every((f) => html.includes(f)));
  t.check("/rooms shows 205 out of order", tiles.some((tile) => tile.number === "205" && tile.status === "Out of order"));
  t.check("sidebar shows every screen to the owner",
    ["/dashboard", "/front-desk", "/tape-chart", "/reservations", "/rooms", "/room-blocks", "/folios"].every((href) => html.includes(`href="${href}"`)));

  const dashboard = (await t.page("/dashboard", cookie)).html;
  t.check("/dashboard shows last night and month to date from folios", !pageError(dashboard) &&
    ["Last night", "Month to date", "Occupancy", "ADR", "RevPAR"].every((s) => dashboard.includes(s)), pageError(dashboard));
  const kpis = await t.odoo(`/dashboard?property_id=${property.id}`, { token });
  t.check("GET /dashboard: in-house guests' last nights are posted", kpis.status === 200 && kpis.data.last_night.rooms_sold > 0 &&
    kpis.data.last_night.room_revenue > 0, JSON.stringify(kpis.data?.last_night));
  const masters = (await t.page("/folios", cookie)).html;
  t.check("/folios lists master folios for the owner", !pageError(masters) && masters.includes("New master folio"), pageError(masters));

  const dirty = roomTiles((await t.page("/rooms?status=dirty", cookie)).html);
  t.check("?status=dirty filters", dirty.length === all.data.counts.dirty && dirty.every((tile) => tile.status === "Dirty"),
    `${dirty.length} tiles, counts.dirty=${all.data.counts.dirty}`);
  const floor2 = all.data.rooms.find((r) => r.floor?.level === 2).floor.id;
  const onFloor2 = roomTiles((await t.page(`/rooms?floor=${floor2}`, cookie)).html);
  t.check("?floor= filters", onFloor2.length === 8 && onFloor2.every((tile) => tile.number.startsWith("2")), `${onFloor2.length} tiles`);
  t.check("bad filter values fall back to all rooms", roomTiles((await t.page("/rooms?status=bogus&floor=abc", cookie)).html).length === 20);

  const anonymous = await t.page("/rooms", null);
  t.check("no session -> redirect to /login", [307, 308].includes(anonymous.status) && anonymous.location?.includes("/login"),
    `${anonymous.status} ${anonymous.location}`);

  const original = room.housekeeping_state;
  const target = original === "dirty" ? "clean" : "dirty";
  const change = await t.action(cookie, "/rooms", "updateRoomState", [room.id, { housekeeping_state: target }]);
  t.check("updateRoomState ok", change.status === 200 && change.value?.ok === true, `status ${change.status}`);
  const after = (await t.odoo(`/rooms?property_id=${property.id}`, { token })).data.rooms.find((r) => r.id === room.id);
  t.check("Odoo saved the change", after.housekeeping_state === target, `${original} -> ${after.housekeeping_state}`);
  const me = (await t.odoo("/me", { token })).data.user;
  t.check("last_changed_by is the signed-in user", after.last_changed_by === me.name, after.last_changed_by);
  const noReason = await t.action(cookie, "/rooms", "updateRoomState", [room.id, { is_out_of_order: true }]);
  t.check("updateRoomState rejects out of order without a reason", noReason.value?.ok === false && /reason/i.test(noReason.value.error));
  const otherField = await t.action(cookie, "/rooms", "updateRoomState", [room.id, { name: "999" }]);
  t.check("updateRoomState rejects other fields", otherField.value?.ok === false);
  const restore = await t.odoo(`/rooms/${room.id}`, { method: "PATCH", token, body: { housekeeping_state: original } });
  t.check("room 101 restored", restore.status === 200 && restore.data.room.housekeeping_state === original);
}
