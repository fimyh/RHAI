"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import {
  ArchiveIcon,
  BotIcon,
  FileTextIcon,
  LogOutIcon,
  SettingsIcon,
  SlidersHorizontalIcon,
  StarIcon,
  UploadIcon,
  UsersIcon,
  WorkflowIcon,
  type LucideIcon,
} from "lucide-react";
import type { Session } from "@/components/app-shell";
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

type NavItem = {
  title: string;
  href: string;
  icon: LucideIcon;
  children?: { title: string; href: string; icon?: LucideIcon }[];
};

const NAV: NavItem[] = [
  {
    title: "Candidates",
    href: "/candidates",
    icon: UsersIcon,
    children: [
      { title: "Filters", href: "/candidates/filters", icon: SlidersHorizontalIcon },
      { title: "Favorites", href: "/candidates/favorites", icon: StarIcon },
      { title: "Archived", href: "/candidates/archived", icon: ArchiveIcon },
    ],
  },
  {
    title: "Documents",
    href: "/documents",
    icon: FileTextIcon,
    children: [{ title: "Upload", href: "/", icon: UploadIcon }],
  },
  { title: "Workflow", href: "/workflow", icon: WorkflowIcon },
  { title: "AI Search", href: "/ai-chat", icon: BotIcon },
];

export function AppSidebar({ session }: { session: Session }) {
  const pathname = usePathname();
  const router = useRouter();

  async function signOut() {
    await fetch("/api/auth/logout", { method: "POST" });
    router.replace("/login");
    router.refresh();
  }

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
          <SidebarGroupLabel>Workspace</SidebarGroupLabel>
          <SidebarGroupContent>
            <SidebarMenu>
              {NAV.map(({ title, href, icon: Icon, children }) => (
                <SidebarMenuItem key={title}>
                  <SidebarMenuButton
                    render={<Link href={href} />}
                    isActive={pathname === href || pathname.startsWith(`${href}/`)}
                    tooltip={title}
                  >
                    <Icon />
                    <span className="group-data-[collapsible=icon]:hidden">{title}</span>
                  </SidebarMenuButton>
                  {children?.length ? (
                    <SidebarMenuSub>
                      {children.map((child) => (
                        <SidebarMenuSubItem key={child.href}>
                          <SidebarMenuSubButton
                            render={<Link href={child.href} />}
                            isActive={pathname === child.href}
                          >
                            {child.icon ? (
                              <child.icon className="size-3.5" aria-hidden="true" />
                            ) : null}
                            <span>{child.title}</span>
                          </SidebarMenuSubButton>
                        </SidebarMenuSubItem>
                      ))}
                    </SidebarMenuSub>
                  ) : null}
                </SidebarMenuItem>
              ))}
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
                    Settings
                  </DropdownMenuItem>
                  <DropdownMenuItem variant="destructive" onClick={() => void signOut()}>
                    <LogOutIcon />
                    Sign out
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
