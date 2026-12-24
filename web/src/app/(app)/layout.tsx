import { Suspense } from "react";

import { MobileNav } from "@/components/app-shell/mobile-nav";
import { SidebarContent, SidebarSkeleton } from "@/components/app-shell/sidebar";

// The frame renders immediately; only the sidebar's content (session cookie) streams in.
export default function AppLayout({ children }: { children: React.ReactNode }) {
  return (
    <div className="min-h-dvh bg-slate-50 md:pl-64">
      <aside className="fixed inset-y-0 left-0 z-30 hidden w-64 border-r border-slate-200 bg-white md:block">
        <Suspense fallback={<SidebarSkeleton />}>
          <SidebarContent />
        </Suspense>
      </aside>
      <MobileNav>
        <Suspense fallback={<SidebarSkeleton />}>
          <SidebarContent />
        </Suspense>
      </MobileNav>
      <main>{children}</main>
    </div>
  );
}
