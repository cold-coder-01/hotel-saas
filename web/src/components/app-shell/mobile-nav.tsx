"use client";

import { useEffect, useState } from "react";

import { CloseIcon, MenuIcon } from "@/components/icons";

/** Phone layout: a top bar with a menu button that slides the sidebar content in from the left. */
export function MobileNav({ children }: { children: React.ReactNode }) {
  const [open, setOpen] = useState(false);

  useEffect(() => {
    if (!open) return;
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") setOpen(false);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open]);

  return (
    <>
      <header className="sticky top-0 z-30 flex h-14 items-center gap-2 border-b border-slate-200 bg-white/95 px-2 backdrop-blur md:hidden">
        <button
          type="button"
          onClick={() => setOpen(true)}
          aria-label="Open menu"
          aria-expanded={open}
          className="flex h-11 w-11 items-center justify-center rounded-lg text-slate-700 hover:bg-slate-100"
        >
          <MenuIcon className="h-6 w-6" />
        </button>
        <span className="text-sm font-semibold text-slate-900">Hotel management</span>
      </header>

      <div className={open ? "fixed inset-0 z-40 md:hidden" : "hidden"}>
        <button
          type="button"
          aria-label="Close menu"
          onClick={() => setOpen(false)}
          className="absolute inset-0 bg-slate-900/40"
        />
        {/* Close after following a link: the drawer stays mounted across navigations. */}
        <div
          className="absolute inset-y-0 left-0 w-72 max-w-[85vw] bg-white shadow-xl"
          onClick={(event) => {
            if ((event.target as HTMLElement).closest("a")) setOpen(false);
          }}
        >
          <button
            type="button"
            onClick={() => setOpen(false)}
            aria-label="Close menu"
            className="absolute right-2 top-3 flex h-10 w-10 items-center justify-center rounded-lg text-slate-500 hover:bg-slate-100"
          >
            <CloseIcon />
          </button>
          {children}
        </div>
      </div>
    </>
  );
}
