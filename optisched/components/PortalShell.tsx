"use client";

import { useState } from "react";
import Link from "next/link";
import { AccountMenu } from "@/lib/auth-client";
import {
  Activity,
  BarChart3,
  CalendarDays,
  Clock,
  Database,
  FlaskConical,
  Menu,
  SlidersHorizontal,
  Users,
  X,
} from "lucide-react";
import { cn } from "@/lib/utils";

interface PortalShellProps {
  role: "admin" | "faculty" | "student";
  userName?: string;
  userEmail?: string;
  title: string;
  subtitle?: string;
  activeTab?: string;
  onTabChange?: (tab: string) => void;
  actions?: React.ReactNode;
  userIsAdmin?: boolean;
  children: React.ReactNode;
}

type NavItem = { id: string; label: string; icon: React.ComponentType<{ className?: string }> };

const NAVIGATION: Record<PortalShellProps["role"], NavItem[]> = {
  admin: [
    { id: "timetable", label: "Timetable", icon: CalendarDays },
    { id: "data", label: "Academic data", icon: Database },
    { id: "timings", label: "Day and period timings", icon: Clock },
    { id: "rules", label: "Scheduling rules", icon: SlidersHorizontal },
    { id: "reports", label: "Reports", icon: BarChart3 },
    { id: "compare", label: "Compare methods", icon: FlaskConical },
    { id: "accounts", label: "Accounts", icon: Users },
    { id: "system", label: "System status", icon: Activity },
  ],
  faculty: [
    { id: "schedule", label: "My timetable", icon: CalendarDays },
    { id: "reports", label: "Rooms and colleagues", icon: BarChart3 },
  ],
  student: [{ id: "schedule", label: "My timetable", icon: CalendarDays }],
};

export function PortalShell({
  role,
  userName = "Academic User",
  userEmail,
  title,
  subtitle,
  activeTab = "schedule",
  onTabChange,
  actions,
  userIsAdmin = false,
  children,
}: PortalShellProps) {
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);

  const roleLabel = { admin: "Administrator", faculty: "Faculty", student: "Student" }[role];
  const navigationItems = NAVIGATION[role];

  return (
    <div className="flex min-h-screen bg-slate-50 text-slate-900 antialiased">
      {/* Mobile Backdrop */}
      {mobileMenuOpen && (
        <div
          className="fixed inset-0 z-40 bg-slate-900/40 backdrop-blur-xs lg:hidden"
          onClick={() => setMobileMenuOpen(false)}
          aria-hidden="true"
        />
      )}

      {/* Sidebar Navigation */}
      <aside
        className={cn(
          "fixed inset-y-0 left-0 z-50 flex w-64 flex-col border-r border-slate-200 bg-white transition-transform duration-200 ease-in-out lg:sticky lg:top-0 lg:h-screen lg:translate-x-0",
          mobileMenuOpen ? "translate-x-0 shadow-xl" : "-translate-x-full"
        )}
      >
        {/* Institutional Branding */}
        <div className="flex h-16 shrink-0 items-center justify-between border-b border-slate-200 px-5">
          <Link
            href="/"
            className="flex items-center gap-2.5 font-semibold text-slate-900"
            onClick={() => setMobileMenuOpen(false)}
          >
            <div className="flex h-8 w-8 items-center justify-center rounded-md bg-slate-900 text-white shadow-xs">
              <CalendarDays className="h-4 w-4" />
            </div>
            <div className="flex flex-col">
              <span className="text-sm font-bold tracking-tight text-slate-900">
                OptiSched
              </span>
              <span className="text-xs text-slate-600">{roleLabel}</span>
            </div>
          </Link>

          <button
            onClick={() => setMobileMenuOpen(false)}
            className="rounded-md p-1.5 text-slate-500 hover:bg-slate-100 lg:hidden"
            aria-label="Close menu"
          >
            <X className="h-5 w-5" />
          </button>
        </div>

        <nav className="flex-1 space-y-0.5 overflow-y-auto px-3 py-4" aria-label="Main">
          {navigationItems.map(({ id, label, icon: Icon }) => (
            <button
              key={id}
              type="button"
              aria-current={activeTab === id ? "page" : undefined}
              onClick={() => {
                onTabChange?.(id);
                setMobileMenuOpen(false);
              }}
              className={cn(
                "flex h-10 w-full items-center gap-3 rounded-md px-3 text-left text-sm font-medium transition-colors",
                activeTab === id ? "bg-slate-900 text-white" : "text-slate-700 hover:bg-slate-100 hover:text-slate-900",
              )}
            >
              <Icon className="h-4 w-4 shrink-0" />
              {label}
            </button>
          ))}
        </nav>

        {/* Administrators can look at the other portals; nobody else can open them */}
        {(role === "admin" || userIsAdmin) && (
          <div className="border-t border-slate-200 px-3 py-3">
            <p className="px-3 pb-1 text-xs text-slate-600">View as</p>
            {[["/admin", "Administrator"], ["/faculty", "Faculty"], ["/student", "Student"]].map(([href, label]) => (
              <Link
                key={href}
                href={href}
                aria-current={href === `/${role}` ? "page" : undefined}
                className={cn(
                  "block rounded-md px-3 py-1.5 text-sm",
                  href === `/${role}` ? "font-medium text-slate-900" : "text-slate-600 hover:bg-slate-100 hover:text-slate-900",
                )}
              >
                {label}
              </Link>
            ))}
          </div>
        )}
        <div className="border-t border-slate-200 px-6 py-4">
          <p className="truncate text-sm font-medium text-slate-900">{userName}</p>
          <p className="truncate text-xs text-slate-600">{userEmail || roleLabel}</p>
        </div>
      </aside>

      {/* Primary Application Shell */}
      <div className="flex min-w-0 flex-1 flex-col">
        {/* Top Header Bar */}
        <header className="sticky top-0 z-30 flex h-16 shrink-0 items-center justify-between border-b border-slate-200 bg-white px-4 sm:px-6 lg:px-8">
          <div className="flex items-center gap-3">
            <button
              onClick={() => setMobileMenuOpen(true)}
              className="rounded-md p-1.5 text-slate-600 hover:bg-slate-100 lg:hidden"
              aria-label="Open navigation menu"
            >
              <Menu className="h-5 w-5" />
            </button>

            <div>
              <h1 className="text-lg font-semibold tracking-tight text-slate-900">
                {title}
              </h1>
              {subtitle && (
                <p className="hidden text-[11.5px] text-slate-500 sm:block">{subtitle}</p>
              )}
            </div>
          </div>

          {/* Action Bar and Profile Menu */}
          <div className="flex items-center gap-2 sm:gap-3">
            {actions}
            <div className="ml-2 flex items-center border-l border-slate-200 pl-3">
              <AccountMenu />
            </div>
          </div>
        </header>

        {/* Main Content Area */}
        <main className="min-w-0 flex-1 px-4 py-6 sm:px-6 lg:px-8">
          <div className="mx-auto w-full max-w-[1600px]">{children}</div>
        </main>
      </div>
    </div>
  );
}
