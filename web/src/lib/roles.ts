// Hotel roles (from hotel_api's /me and login) and the navigation built on them.
// No server-only imports: shared by server components and the mobile nav.

export const HOTEL_ROLES = ["owner", "manager", "front_desk", "housekeeping"] as const;
export type HotelRole = (typeof HOTEL_ROLES)[number];

export const ROLE_LABELS: Record<HotelRole, string> = {
  owner: "Owner",
  manager: "Manager",
  front_desk: "Front desk",
  housekeeping: "Housekeeping",
};

export type NavIcon = "dashboard" | "front_desk" | "reservations" | "tape_chart" | "rooms" | "out_of_order" | "folios";
export type NavItem = { href: string; label: string; icon: NavIcon };

// Roles that may work with reservations and guests (hotel_api enforces the same in Odoo).
const FRONT_DESK_ROLES: readonly HotelRole[] = ["owner", "manager", "front_desk"];

// Add later screens here. `roles: "all"` = every hotel user.
const NAV: (NavItem & { roles: readonly HotelRole[] | "all" })[] = [
  { href: "/dashboard", label: "Dashboard", icon: "dashboard", roles: ["owner", "manager"] },
  { href: "/front-desk", label: "Front desk", icon: "front_desk", roles: FRONT_DESK_ROLES },
  { href: "/tape-chart", label: "Tape chart", icon: "tape_chart", roles: FRONT_DESK_ROLES },
  { href: "/reservations", label: "Reservations", icon: "reservations", roles: FRONT_DESK_ROLES },
  { href: "/rooms", label: "Rooms", icon: "rooms", roles: "all" },
  { href: "/room-blocks", label: "Out of order", icon: "out_of_order", roles: ["owner", "manager"] },
  { href: "/folios", label: "Master folios", icon: "folios", roles: ["owner", "manager"] },
];

export function navFor(roles: readonly HotelRole[]): NavItem[] {
  return NAV.filter((item) => item.roles === "all" || item.roles.some((role) => roles.includes(role))).map(
    ({ href, label, icon }) => ({ href, label, icon }),
  );
}

export function canUseFrontDesk(roles: readonly HotelRole[]): boolean {
  return FRONT_DESK_ROLES.some((role) => roles.includes(role));
}

/** Owner and Manager: planning screens such as out-of-order blocks. */
export function canManage(roles: readonly HotelRole[]): boolean {
  return roles.includes("owner") || roles.includes("manager");
}

export function canSeeDashboard(roles: readonly HotelRole[]): boolean {
  return roles.includes("owner") || roles.includes("manager");
}

/** Where a user lands after signing in. */
export function homePath(roles: readonly HotelRole[]): string {
  if (canSeeDashboard(roles)) return "/dashboard";
  return canUseFrontDesk(roles) ? "/front-desk" : "/rooms";
}

/** The user's most powerful role, for display. */
export function primaryRoleLabel(roles: readonly HotelRole[]): string | null {
  const role = HOTEL_ROLES.find((r) => roles.includes(r));
  return role ? ROLE_LABELS[role] : null;
}
