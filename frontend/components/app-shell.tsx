"use client";

import { usePathname, useRouter } from "next/navigation";
import { createContext, useContext, useEffect, useState, type ReactNode } from "react";
import Link from "next/link";
import { AppSidebar } from "@/components/app-sidebar";
import { SidebarInset, SidebarProvider, SidebarTrigger } from "@/components/ui/sidebar";
import {
  Breadcrumb,
  BreadcrumbItem,
  BreadcrumbLink,
  BreadcrumbPage,
  BreadcrumbSeparator,
} from "@/components/ui/breadcrumb";

export type Session = { username: string; role: string; permissions: string[] };

const SessionContext = createContext<Session | null>(null);

function getPageTitle(pathname: string): string {
  const titles: Record<string, string> = {
    "/dashboard": "Dashboard",
    "/documents": "Documents",
    "/candidates": "Candidates",
    "/candidates/filters": "Search",
    "/candidates/favorites": "Favorites",
    "/candidates/archived": "Archived",
    "/workflow": "Workflow",
    "/ai-chat": "AI Search",
    "/users": "Users & Roles",
    "/audit": "Audit Log",
    "/settings": "Settings",
  };
  // Match dynamic routes like /candidates/:documentId
  if (pathname.startsWith("/candidates/") && pathname !== "/candidates") {
    return "Candidate Details";
  }
  return titles[pathname] ?? pathname;
}

/** `null` until the session check succeeds; unknown roles are treated as read-only. */
export function useSession() {
  return useContext(SessionContext);
}

export function AppShell({ children }: { children: ReactNode }) {
  const pathname = usePathname();
  const router = useRouter();
  const isLogin = pathname === "/login";
  const [session, setSession] = useState<Session | null>(null);

  // Re-check on every navigation: a role/permission edit revokes the old token server-side.
  useEffect(() => {
    if (isLogin) return;
    let active = true;
    fetch("/api/auth/me", { cache: "no-store" })
      .then((response) => {
        if (!response.ok) throw new Error("not authenticated");
        return response.json() as Promise<Session>;
      })
      .then((value) => {
        if (active) setSession(value);
      })
      .catch(() => {
        if (active) router.replace("/login");
      });
    return () => {
      active = false;
    };
  }, [isLogin, pathname, router]);

  if (isLogin) return <>{children}</>;

  if (!session) {
    return (
      <div className="flex min-h-screen items-center justify-center text-sm text-muted-foreground">
        Checking session…
      </div>
    );
  }

  return (
    <SessionContext.Provider value={session}>
      <SidebarProvider>
        <AppSidebar session={session} />
        <SidebarInset>
          <header className="flex h-14 shrink-0 items-center gap-3 border-b px-4">
            <SidebarTrigger />
            <nav className="flex-1" aria-label="Breadcrumb">
              <Breadcrumb>
                <BreadcrumbItem>
                  <BreadcrumbLink href="/dashboard">Dashboard</BreadcrumbLink>
                </BreadcrumbItem>
                <BreadcrumbSeparator />
                <BreadcrumbItem>
                  <BreadcrumbPage>{getPageTitle(pathname)}</BreadcrumbPage>
                </BreadcrumbItem>
              </Breadcrumb>
            </nav>
            <span className="text-sm text-muted-foreground whitespace-nowrap">
              {session.username} · {session.role}
            </span>
          </header>
          {children}
        </SidebarInset>
      </SidebarProvider>
    </SessionContext.Provider>
  );
}
