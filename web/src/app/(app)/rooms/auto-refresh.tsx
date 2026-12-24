"use client";

import { useRouter } from "next/navigation";
import { useEffect } from "react";

/**
 * Keeps the room map current: re-renders the route every `intervalMs` while the tab is
 * visible, and as soon as the user comes back to it. Client state (open panel, typed
 * reason) is kept. Replace with push updates (Odoo bus / SSE) later.
 */
export function AutoRefresh({ intervalMs = 30_000 }: { intervalMs?: number }) {
  const router = useRouter();

  useEffect(() => {
    const refreshIfVisible = () => {
      if (document.visibilityState === "visible") router.refresh();
    };
    const timer = window.setInterval(refreshIfVisible, intervalMs);
    document.addEventListener("visibilitychange", refreshIfVisible);
    window.addEventListener("focus", refreshIfVisible);
    return () => {
      window.clearInterval(timer);
      document.removeEventListener("visibilitychange", refreshIfVisible);
      window.removeEventListener("focus", refreshIfVisible);
    };
  }, [router, intervalMs]);

  return null;
}
