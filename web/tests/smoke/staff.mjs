// Rooms as staff: Housekeeping and Front Desk sign in, see the room map and change a room's state.
import { pageError, roomTiles, streamedRedirect } from "./lib.mjs";

export const name = "staff";

export async function run(t) {
  const staff = [
    { key: "housekeeping", label: "Housekeeping", home: "/rooms", nav: ["/rooms"] },
    { key: "frontDesk", label: "Front desk", home: "/front-desk", nav: ["/front-desk", "/tape-chart", "/reservations", "/rooms"] },
  ];
  for (const user of staff) {
    const credentials = t.cfg.users[user.key];
    console.log(`\n== ${user.label} (${credentials.login})`);
    const session = await t.signIn(credentials);
    t.check("sign in via the /login form", Boolean(session.cookie) && [303, 307].includes(session.status), `${session.status} -> ${session.location}`);
    t.check(`lands on ${user.home}`, session.location?.endsWith(user.home), session.location);
    if (!session.cookie) continue;

    const { status, html } = await t.page("/rooms", session.cookie);
    const tiles = roomTiles(html);
    t.check("/rooms renders 20 room tiles", status === 200 && tiles.length === 20, `status ${status}, tiles ${tiles.length}`);
    t.check("/rooms has no error", !pageError(html), pageError(html));
    t.check(`sidebar links: ${user.nav.join(" ")}; no dashboard, out-of-order planning or master folios`,
      user.nav.every((href) => html.includes(`href="${href}"`)) && !html.includes('href="/dashboard"') && !html.includes('href="/room-blocks"') && !html.includes('href="/folios"'));

    const dashboard = await t.page("/dashboard", session.cookie);
    t.check(`/dashboard sends ${user.label} to ${user.home}`,
      streamedRedirect(dashboard.html).includes(user.home) && !dashboard.html.includes("Revenue and occupancy"),
      streamedRedirect(dashboard.html));

    // Change room 101 through the real Server Action, then put it back.
    const room = tiles.find((tile) => tile.number === "101");
    const roomId = Number(html.match(/\\?"id\\?":(\d+),\\?"number\\?":\\?"101\\?"/)?.[1]);
    if (!t.check("found room 101 on the page", Boolean(room && roomId))) continue;
    const original = { Clean: "clean", Dirty: "dirty", Inspected: "inspected" }[room.status];
    if (!original) {
      t.check("room 101 is in service (seed)", false, room.status);
      continue;
    }
    const target = original === "dirty" ? "clean" : "dirty";
    const change = await t.action(session.cookie, "/rooms", "updateRoomState", [roomId, { housekeeping_state: target }]);
    t.check(`room 101 ${original} -> ${target} via Server Action`, change.value?.ok === true, change.value?.error);
    const back = await t.action(session.cookie, "/rooms", "updateRoomState", [roomId, { housekeeping_state: original }]);
    t.check(`room 101 back to ${original}`, back.value?.ok === true, back.value?.error);
  }
}
