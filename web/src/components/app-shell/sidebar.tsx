import { logout } from "@/app/actions/auth";
import { SignOutIcon } from "@/components/icons";
import { requireSession } from "@/lib/auth";
import { navFor, primaryRoleLabel } from "@/lib/roles";

import { NavLinks } from "./nav-links";

function initials(name: string): string {
  return name
    .split(" ")
    .map((part) => part[0])
    .join("")
    .slice(0, 2)
    .toUpperCase();
}

/** Hotel name, navigation and the signed-in user. Reads only the session cookie (no Odoo call). */
export async function SidebarContent() {
  const { session } = await requireSession();
  const { user } = session;
  const roles = user.roles ?? [];
  const role = primaryRoleLabel(roles);

  return (
    <div className="flex h-full flex-col">
      <div className="border-b border-slate-200 px-5 py-5">
        <p className="text-xs font-medium uppercase tracking-[0.18em] text-teal-700">Hotel</p>
        <p className="mt-1 truncate font-semibold text-slate-900">{user.company.name}</p>
      </div>

      <NavLinks items={navFor(roles)} />

      <div className="flex items-center gap-3 border-t border-slate-200 px-4 py-4">
        <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-full bg-teal-700 text-sm font-semibold text-white">
          {initials(user.name)}
        </div>
        <div className="min-w-0 flex-1">
          <p className="truncate text-sm font-medium text-slate-900">{user.name}</p>
          <p className="truncate text-xs text-slate-500">{role ?? user.login}</p>
        </div>
        <form action={logout}>
          <button
            type="submit"
            aria-label="Sign out"
            title="Sign out"
            className="flex h-10 w-10 items-center justify-center rounded-lg text-slate-500 transition hover:bg-slate-100 hover:text-slate-900"
          >
            <SignOutIcon />
          </button>
        </form>
      </div>
    </div>
  );
}

export function SidebarSkeleton() {
  return (
    <div className="flex h-full flex-col">
      <div className="border-b border-slate-200 px-5 py-5">
        <div className="h-3 w-12 rounded bg-slate-100" />
        <div className="mt-2 h-5 w-36 animate-pulse rounded bg-slate-100" />
      </div>
      <div className="space-y-2 px-3 py-4">
        <div className="h-11 animate-pulse rounded-lg bg-slate-100" />
        <div className="h-11 animate-pulse rounded-lg bg-slate-100" />
      </div>
    </div>
  );
}
