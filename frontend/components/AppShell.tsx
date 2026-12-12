"use client";

import clsx from "clsx";
import {
  Activity, BarChart3, Headphones, LayoutDashboard, LogOut,
  Menu, ScrollText, Settings, X, Zap,
} from "lucide-react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useEffect, useState } from "react";

import { api, tokenStore } from "@/lib/api";
import type { Admin } from "@/lib/types";

const NAV = [
  { href: "/dashboard", label: "Overview", icon: LayoutDashboard },
  { href: "/dashboard/complaints", label: "Complaints", icon: ScrollText },
  { href: "/dashboard/calls", label: "Call Monitoring", icon: Headphones },
  { href: "/dashboard/live-call", label: "Live Call Test", icon: Activity },
  { href: "/dashboard/settings", label: "System Status", icon: Settings },
];

export function AppShell({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
  const router = useRouter();
  const [admin, setAdmin] = useState<Admin | null>(null);
  const [checking, setChecking] = useState(true);
  const [mobileOpen, setMobileOpen] = useState(false);

  useEffect(() => {
    if (!tokenStore.get()) {
      router.replace("/login");
      return;
    }
    api.me()
      .then(setAdmin)
      .catch(() => router.replace("/login"))
      .finally(() => setChecking(false));
  }, [router]);

  useEffect(() => setMobileOpen(false), [pathname]);

  if (checking) {
    return (
      <div className="flex min-h-screen items-center justify-center">
        <div className="flex items-center gap-3 text-slate-500">
          <Zap className="h-5 w-5 animate-pulse text-brand-600" />
          <span className="text-sm">Checking session…</span>
        </div>
      </div>
    );
  }

  const logout = () => {
    tokenStore.clear();
    router.replace("/login");
  };

  const sidebar = (
    <div className="flex h-full flex-col">
      <div className="flex items-center gap-2.5 border-b border-slate-800/60 px-5 py-5">
        <div className="rounded-lg bg-power-500 p-1.5">
          <Zap className="h-5 w-5 text-slate-900" aria-hidden />
        </div>
        <div>
          <p className="text-sm font-semibold text-white">Voice2KSEB</p>
          <p className="text-[11px] text-slate-400">Admin Console</p>
        </div>
      </div>

      <nav className="flex-1 space-y-1 px-3 py-4">
        {NAV.map(({ href, label, icon: Icon }) => {
          const active = pathname === href || (href !== "/dashboard" && pathname.startsWith(href));
          return (
            <Link
              key={href}
              href={href}
              className={clsx(
                "flex items-center gap-3 rounded-lg px-3 py-2 text-sm font-medium transition-colors",
                active
                  ? "bg-brand-600 text-white"
                  : "text-slate-300 hover:bg-slate-800/60 hover:text-white",
              )}
            >
              <Icon className="h-4 w-4" aria-hidden />
              {label}
            </Link>
          );
        })}
      </nav>

      <div className="border-t border-slate-800/60 p-3">
        <div className="mb-2 px-2">
          <p className="truncate text-sm font-medium text-white">{admin?.full_name}</p>
          <p className="truncate text-[11px] text-slate-400">{admin?.email}</p>
        </div>
        <button
          type="button"
          onClick={logout}
          className="flex w-full items-center gap-3 rounded-lg px-3 py-2 text-sm text-slate-300 hover:bg-slate-800/60 hover:text-white"
        >
          <LogOut className="h-4 w-4" aria-hidden /> Sign out
        </button>
      </div>
    </div>
  );

  return (
    <div className="min-h-screen bg-slate-50">
      {/* Desktop sidebar */}
      <aside className="fixed inset-y-0 left-0 z-30 hidden w-64 bg-slate-900 lg:block">
        {sidebar}
      </aside>

      {/* Mobile drawer */}
      {mobileOpen && (
        <div className="fixed inset-0 z-40 lg:hidden">
          <div
            className="absolute inset-0 bg-slate-900/60"
            onClick={() => setMobileOpen(false)}
            aria-hidden
          />
          <aside className="absolute inset-y-0 left-0 w-64 bg-slate-900">{sidebar}</aside>
        </div>
      )}

      <div className="lg:pl-64">
        <header className="sticky top-0 z-20 flex h-16 items-center justify-between border-b border-slate-200 bg-white/90 px-4 backdrop-blur sm:px-6">
          <div className="flex items-center gap-3">
            <button
              type="button"
              className="rounded-lg p-2 text-slate-600 hover:bg-slate-100 lg:hidden"
              onClick={() => setMobileOpen((v) => !v)}
              aria-label="Toggle navigation"
            >
              {mobileOpen ? <X className="h-5 w-5" /> : <Menu className="h-5 w-5" />}
            </button>
            <div>
              <h1 className="text-sm font-semibold text-slate-900">
                {NAV.find((n) => pathname === n.href || (n.href !== "/dashboard" && pathname.startsWith(n.href)))?.label ??
                  "Dashboard"}
              </h1>
              <p className="hidden text-[11px] text-slate-400 sm:block">
                Demo project · not affiliated with KSEB
              </p>
            </div>
          </div>
          <div className="flex items-center gap-2">
            <span className="badge bg-amber-50 text-amber-700 ring-1 ring-inset ring-amber-200">
              <BarChart3 className="mr-1 h-3 w-3" aria-hidden /> Demo data
            </span>
          </div>
        </header>
        <main className="p-4 sm:p-6">{children}</main>
      </div>
    </div>
  );
}
