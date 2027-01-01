"use client";

import { useQueryClient } from "@tanstack/react-query";
import { motion } from "framer-motion";
import { LogOut, Menu, Moon, Sun } from "lucide-react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useTheme } from "next-themes";
import { type ReactNode, useState } from "react";

import { Logo } from "@/components/logo";
import { Notifications } from "@/components/notifications";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/card";
import { Sheet } from "@/components/ui/sheet";
import { api, ApiError, useDataProfile, useMe } from "@/lib/api";
import { formatDay } from "@/lib/format";
import { NAVIGATION } from "@/lib/navigation";
import { cn } from "@/lib/utils";

function Navigation({ id, onNavigate }: { id: string; onNavigate?: () => void }) {
  const pathname = usePathname();
  return (
    <nav aria-label="Main" className="flex-1 space-y-5 overflow-y-auto px-3 py-4">
      {NAVIGATION.map(({ group, modules }) => (
        <div key={group}>
          <h2 className="px-2.5 pb-1.5 text-xs font-medium text-muted-foreground">{group}</h2>
          <ul className="space-y-0.5">
            {modules.map(({ slug, title, icon: Icon, planned }) => {
              const active = pathname === `/${slug}`;
              return (
                <li key={slug}>
                  <Link
                    href={`/${slug}`}
                    onClick={onNavigate}
                    aria-current={active ? "page" : undefined}
                    className={cn(
                      "relative flex h-9 items-center gap-2.5 rounded-lg px-2.5 text-sm transition-colors",
                      active
                        ? "font-medium text-foreground"
                        : "text-muted-foreground hover:text-foreground",
                    )}
                  >
                    {active && (
                      <motion.span
                        layoutId={`active-${id}`}
                        transition={{ duration: 0.2, ease: "easeOut" }}
                        className="absolute inset-0 rounded-lg bg-primary/14 ring-1 ring-primary/35 ring-inset"
                      />
                    )}
                    <Icon className={cn("relative size-4", active && "text-primary-text")} />
                    <span className="relative truncate">{title}</span>
                    {planned && (
                      <span className="relative ml-auto text-xs whitespace-nowrap">
                        <span className="sr-only">Not built yet, planned for phase</span>
                        <span aria-hidden>Ph.</span> {planned.phase}
                      </span>
                    )}
                  </Link>
                </li>
              );
            })}
          </ul>
        </div>
      ))}
    </nav>
  );
}

function Account() {
  const { data: me } = useMe();
  const router = useRouter();
  const queryClient = useQueryClient();
  if (!me) return <Skeleton className="m-4 h-10" />;

  async function signOut() {
    await api("/auth/logout", { method: "POST" });
    queryClient.clear();
    router.replace("/login");
  }
  return (
    <div className="flex items-center gap-2 border-t px-4 py-3">
      <div className="min-w-0 flex-1">
        <p className="truncate text-sm font-medium">
          {me.name} <span className="font-normal text-muted-foreground">({me.role})</span>
        </p>
        <p className="truncate text-xs text-muted-foreground">{me.organization.name}</p>
      </div>
      <Button variant="ghost" size="icon" aria-label="Sign out" onClick={signOut}>
        <LogOut />
      </Button>
    </div>
  );
}

function ThemeToggle() {
  const { resolvedTheme, setTheme } = useTheme();
  return (
    <Button
      variant="ghost"
      size="icon"
      aria-label="Switch between dark and light theme"
      onClick={() => setTheme(resolvedTheme === "dark" ? "light" : "dark")}
    >
      <Sun className="hidden dark:block" />
      <Moon className="dark:hidden" />
    </Button>
  );
}

export function AppShell({ children }: { children: ReactNode }) {
  const [menuOpen, setMenuOpen] = useState(false);
  const me = useMe();
  const { data: profile } = useDataProfile();

  // Nothing private renders until the session is confirmed. A 401 is already redirecting.
  if (!me.data) {
    const failed = me.error && !(me.error instanceof ApiError && me.error.status === 401);
    return (
      <main className="grid min-h-dvh place-items-center p-6">
        {failed ? (
          <div role="alert" className="max-w-sm text-center text-sm">
            <p>{me.error.message}</p>
            <Button className="mt-4" onClick={() => me.refetch()}>
              Try again
            </Button>
          </div>
        ) : (
          <Logo className="animate-pulse" />
        )}
      </main>
    );
  }

  return (
    <div className="lg:pl-64">
      <a
        href="#content"
        className="sr-only z-50 rounded-lg bg-primary-solid px-4 py-2 text-white focus:not-sr-only focus:fixed focus:top-3 focus:left-3"
      >
        Skip to content
      </a>
      <aside className="fixed inset-y-0 left-0 z-30 hidden w-64 flex-col border-r bg-sidebar lg:flex">
        <Link href="/" className="flex h-14 items-center border-b px-5">
          <Logo />
        </Link>
        <Navigation id="side" />
        <Account />
      </aside>
      <Sheet open={menuOpen} onOpenChange={setMenuOpen} side="left" title={<Logo />}>
        <Navigation id="menu" onNavigate={() => setMenuOpen(false)} />
        <Account />
      </Sheet>

      <header className="sticky top-0 z-20 flex h-14 items-center gap-3 border-b bg-background/80 px-4 backdrop-blur-md sm:px-6">
        <Button
          variant="ghost"
          size="icon"
          className="-ml-2 lg:hidden"
          aria-label="Open menu"
          onClick={() => setMenuOpen(true)}
        >
          <Menu />
        </Button>
        <p className="min-w-0 truncate text-[13px] text-muted-foreground">
          {profile?.is_synthetic && (
            <span className="mr-2 rounded-md bg-warning/12 px-2 py-1 font-medium text-warning">
              Synthetic data
            </span>
          )}
          {profile?.history && (
            <span className="max-sm:hidden">Data through {formatDay(profile.history.end)}</span>
          )}
        </p>
        <div className="ml-auto flex">
          <Notifications />
          <ThemeToggle />
        </div>
      </header>
      <main id="content" className="mx-auto max-w-[1480px] p-4 sm:p-6">
        {children}
      </main>
    </div>
  );
}
