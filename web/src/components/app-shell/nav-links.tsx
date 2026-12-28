"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";

import {
  DashboardIcon,
  FoliosIcon,
  FrontDeskIcon,
  OutOfOrderIcon,
  ReservationsIcon,
  RoomsIcon,
  TapeChartIcon,
} from "@/components/icons";
import type { NavIcon, NavItem } from "@/lib/roles";

const ICONS: Record<NavIcon, typeof RoomsIcon> = {
  dashboard: DashboardIcon,
  front_desk: FrontDeskIcon,
  reservations: ReservationsIcon,
  tape_chart: TapeChartIcon,
  rooms: RoomsIcon,
  out_of_order: OutOfOrderIcon,
  folios: FoliosIcon,
};

export function NavLinks({ items }: { items: NavItem[] }) {
  const pathname = usePathname();
  return (
    <nav aria-label="Main" className="flex-1 space-y-1 px-3 py-4">
      {items.map((item) => {
        const active = pathname === item.href || pathname.startsWith(`${item.href}/`);
        const ItemIcon = ICONS[item.icon];
        return (
          <Link
            key={item.href}
            href={item.href}
            aria-current={active ? "page" : undefined}
            className={`flex min-h-11 items-center gap-3 rounded-lg px-3 text-sm font-medium transition ${
              active ? "bg-teal-50 text-teal-800" : "text-slate-600 hover:bg-slate-100 hover:text-slate-900"
            }`}
          >
            <ItemIcon className={`h-5 w-5 ${active ? "text-teal-700" : "text-slate-400"}`} />
            {item.label}
          </Link>
        );
      })}
    </nav>
  );
}
