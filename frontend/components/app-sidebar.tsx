"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import {
  ArchiveIcon,
  BotIcon,
  FileTextIcon,
  LayoutDashboardIcon,
  LogOutIcon,
  ScrollTextIcon,
  SettingsIcon,
  SlidersHorizontalIcon,
  StarIcon,
  UploadIcon,
  UserCogIcon,
  UsersIcon,
  WorkflowIcon,
  type LucideIcon,
} from "lucide-react";
import type { Session } from "@/components/app-shell";
import type { Permission } from "@/lib/users";
import { Avatar, AvatarFallback } from "@/components/ui/avatar";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuGroup,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import {
  Sidebar,
  SidebarContent,
  SidebarFooter,
  SidebarGroup,
  SidebarGroupContent,
  SidebarGroupLabel,
  SidebarHeader,
  SidebarMenu,
  SidebarMenuButton,
  SidebarMenuItem,
  SidebarMenuSub,
  SidebarMenuSubButton,
  SidebarMenuSubItem,
  SidebarRail,
} from "@/components/ui/sidebar";
import { useLanguage } from "@/lib/i18n";

type NavItem = {
  titleKey: string;
  href: string;
  icon: LucideIcon;
  requires?: Permission;
  children?: { titleKey: string; href: string; icon?: LucideIcon; requires?: Permission }[];
};

function getNav(t: (key: string) => string): NavItem[] {
  return [
    { titleKey: "dashboard", href: "/dashboard", icon: LayoutDashboardIcon },
    {
      titleKey: "candidates",
      href: "/candidates",
      icon: UsersIcon,
      children: [
        { titleKey: "candidatesFilters", href: "/candidates/filters", icon: SlidersHorizontalIcon },
        { titleKey: "candidatesFavorites", href: "/candidates/favorites", icon: StarIcon },
        { titleKey: "candidatesArchived", href: "/candidates/archived", icon: ArchiveIcon, requires: "view_archived" },
      ],
    },
    {
      titleKey: "documents",
      href: "/documents",
      icon: FileTextIcon,
      children: [{ titleKey: "upload", href: "/", icon: UploadIcon, requires: "upload" }],
    },
    { titleKey: "workflow", href: "/workflow", icon: WorkflowIcon, requires: "view_workflow" },
    { titleKey: "aiSearch", href: "/ai-chat", icon: BotIcon, requires: "ai_search" },
    { titleKey: "users", href: "/users", icon: UserCogIcon, requires: "manage_users" },
    { titleKey: "auditLog", href: "/audit", icon: ScrollTextIcon, requires: "manage_users" },
  ];
}

export function AppSidebar({ session }: { session: Session }) {
  const pathname = usePathname();
  const router = useRouter();
  const permissions = session.permissions ?? [];
  const { t } = useLanguage();

  async function signOut() {
    await fetch("/api/auth/logout", { method: "POST" });
    router.replace("/login");
    router.refresh();
  }

  const nav = getNav(t);

  return (
    <Sidebar collapsible="icon">
      <SidebarHeader className="px-2 py-3">
        <div className="flex items-center gap-2 px-2 group-data-[collapsible=icon]:justify-center group-data-[collapsible=icon]:px-0">
          <div className="flex size-8 shrink-0 items-center justify-center rounded-lg bg-primary text-xs font-semibold text-primary-foreground shadow-sm">
            R
          </div>
          <span className="truncate text-sm font-semibold group-data-[collapsible=icon]:hidden">RHAI</span>
        </div>
      </SidebarHeader>
      <SidebarContent>
        <SidebarGroup>
          <SidebarGroupLabel>{t("workspace") || "Workspace"}</SidebarGroupLabel>
          <SidebarGroupContent>
            <SidebarMenu>
              {nav.filter(({ requires }) => !requires || permissions.includes(requires)).map(
                ({ titleKey, href, icon: Icon, children }) => {
                  const visibleChildren = children?.filter(
                    ({ requires }) => !requires || permissions.includes(requires),
                  );
                  return (
                    <SidebarMenuItem key={titleKey}>
                      <SidebarMenuButton
                        render={<Link href={href} />}
                        isActive={pathname === href || pathname.startsWith(`${href}/`)}
                        tooltip={t(titleKey)}
                      >
                        <Icon />
                        <span className="group-data-[collapsible=icon]:hidden">{t(titleKey)}</span>
                      </SidebarMenuButton>
                      {visibleChildren?.length ? (
                        <SidebarMenuSub>
                          {visibleChildren.map((child) => (
                            <SidebarMenuSubItem key={child.href}>
                              <SidebarMenuSubButton
                                render={<Link href={child.href} />}
                                isActive={pathname === child.href}
                              >
                                {child.icon ? (
                                  <child.icon className="size-3.5" aria-hidden="true" />
                                ) : null}
                                <span>{t(child.titleKey)}</span>
                              </SidebarMenuSubButton>
                            </SidebarMenuSubItem>
                          ))}
                        </SidebarMenuSub>
                      ) : null}
                    </SidebarMenuItem>
                  );
                },
              )}
            </SidebarMenu>
          </SidebarGroupContent>
        </SidebarGroup>
      </SidebarContent>
      <SidebarFooter>
        <SidebarMenu>
          <SidebarMenuItem>
            <DropdownMenu>
              <DropdownMenuTrigger
                render={<SidebarMenuButton size="lg" className="cursor-pointer" />}
              >
                <Avatar size="sm">
                  <AvatarFallback>{session.username.slice(0, 2).toUpperCase()}</AvatarFallback>
                </Avatar>
                <div className="grid min-w-0 flex-1 text-left leading-tight group-data-[collapsible=icon]:hidden">
                  <span className="truncate text-sm font-medium">{session.username}</span>
                  <span className="truncate text-xs text-muted-foreground">{session.role}</span>
                </div>
              </DropdownMenuTrigger>
              <DropdownMenuContent side="top" align="start" className="min-w-56">
                <DropdownMenuGroup>
                  <DropdownMenuLabel>
                    <div className="flex items-center gap-2">
                      <Avatar size="sm">
                        <AvatarFallback>
                          {session.username.slice(0, 2).toUpperCase()}
                        </AvatarFallback>
                      </Avatar>
                      <div className="grid min-w-0 leading-tight">
                        <span className="truncate text-sm font-medium text-foreground">
                          {session.username}
                        </span>
                        <span className="truncate text-xs text-muted-foreground">
                          {session.role}
                        </span>
                      </div>
                    </div>
                  </DropdownMenuLabel>
                  <DropdownMenuSeparator />
                  <DropdownMenuItem onClick={() => router.push("/settings")}>
                    <SettingsIcon />
                    {t("settings")}
                  </DropdownMenuItem>
                  <DropdownMenuItem variant="destructive" onClick={() => void signOut()}>
                    <LogOutIcon />
                    {t("signOut")}
                  </DropdownMenuItem>
                </DropdownMenuGroup>
              </DropdownMenuContent>
            </DropdownMenu>
          </SidebarMenuItem>
        </SidebarMenu>
      </SidebarFooter>
      <SidebarRail />
    </Sidebar>
  );
}
