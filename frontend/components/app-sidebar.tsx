"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import {
  ArchiveIcon,
  BotIcon,
  FileTextIcon,
  SettingsIcon,
  SlidersHorizontalIcon,
  StarIcon,
  UploadIcon,
  UsersIcon,
  WorkflowIcon,
  type LucideIcon,
} from "lucide-react";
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
  { title: "AI Chat", href: "/ai-chat", icon: BotIcon },
];

export function AppSidebar() {
  const pathname = usePathname();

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
            <SidebarMenuButton
              render={<Link href="/settings" />}
              isActive={pathname === "/settings"}
              tooltip="Settings"
            >
              <SettingsIcon />
              <span className="group-data-[collapsible=icon]:hidden">Settings</span>
            </SidebarMenuButton>
          </SidebarMenuItem>
        </SidebarMenu>
      </SidebarFooter>
      <SidebarRail />
    </Sidebar>
  );
}
