"use client";

import { useTranslations } from "next-intl";
import { useCallback, useEffect, useState } from "react";
import { LanguageSwitcher } from "@/components/language-switcher";
import { Button, Notice } from "@/components/ui";
import { Link, usePathname, useRouter } from "@/i18n/navigation";
import { api, ApiError, unwrap } from "@/lib/api/client";
import { useMessages } from "@/lib/forms";
import { SessionContext, type Me } from "@/lib/session";

const NAV = [
  { href: "/dashboard", key: "overview", permission: null },
  { href: "/dashboard/frontdesk", key: "frontdesk", permission: "frontdesk.operate" },
  { href: "/dashboard/calendar", key: "calendar", permission: "reservations.view" },
  { href: "/dashboard/reservations", key: "reservations", permission: "reservations.view" },
  { href: "/dashboard/guests", key: "guests", permission: "guests.view" },
  { href: "/dashboard/housekeeping", key: "housekeeping", permission: "housekeeping.view" },
  // Settings live here too, and the system administrator may configure without seeing money.
  {
    href: "/dashboard/payments",
    key: "payments",
    permission: "payments.view payments.configure invoices.configure",
  },
  { href: "/dashboard/invoices", key: "invoices", permission: "invoices.view" },
  { href: "/dashboard/reports", key: "reports", permission: "analytics.operations" },
  { href: "/dashboard/rooms", key: "rooms", permission: "rooms.view" },
  { href: "/dashboard/rates", key: "rates", permission: "rates.view" },
  { href: "/dashboard/taxes", key: "taxes", permission: "tax.view" },
  { href: "/dashboard/maintenance", key: "maintenance", permission: "maintenance.report" },
  { href: "/dashboard/website", key: "website", permission: "hotel.configure" },
  { href: "/dashboard/users", key: "users", permission: "accounts.manage" },
  { href: "/dashboard/settings", key: "settings", permission: "hotel.view" },
  { href: "/dashboard/audit", key: "audit", permission: "audit.view" },
  { href: "/dashboard/security", key: "security", permission: null },
] as const;

export default function DashboardLayout({ children }: { children: React.ReactNode }) {
  const t = useTranslations("nav");
  const common = useTranslations("common");
  const router = useRouter();
  const pathname = usePathname();
  const { errorText } = useMessages();
  const [me, setMe] = useState<Me>();
  const [error, setError] = useState<string>();

  const reload = useCallback(async () => {
    try {
      setMe(await unwrap(api.GET("/api/v1/auth/me")));
      setError(undefined);
    } catch (caught) {
      if (caught instanceof ApiError && caught.problem.status === 401) router.replace("/login");
      else setError(errorText(caught));
    }
  }, [router, errorText]);

  useEffect(() => {
    // State is set only after the request resolves.
    // eslint-disable-next-line react-hooks/set-state-in-effect
    void reload();
  }, [reload]);

  const mustEnrol = me?.must_set_up_2fa && pathname !== "/dashboard/security";
  useEffect(() => {
    if (mustEnrol) router.replace("/dashboard/security");
  }, [mustEnrol, router]);

  if (error)
    return (
      <div className="mx-auto flex max-w-sm flex-col gap-3 p-8">
        <Notice tone="error">{error}</Notice>
        <Button onClick={reload}>{common("retry")}</Button>
      </div>
    );
  if (!me || mustEnrol) return <p className="p-8 text-sm text-muted">{common("loading")}</p>;

  const items = NAV.filter(
    (item) =>
      !item.permission ||
      (!me.must_set_up_2fa &&
        item.permission.split(" ").some((code) => me.permissions.includes(code))),
  );

  async function signOut() {
    await api.POST("/api/v1/auth/logout").catch(() => undefined);
    router.replace("/login");
  }

  return (
    <SessionContext.Provider value={{ me, reload }}>
      <div className="min-h-dvh md:grid md:grid-cols-[14rem_1fr] print:block">
        <aside className="flex flex-col print:hidden gap-4 bg-ink p-4 text-paper md:sticky md:top-0 md:h-dvh md:overflow-y-auto">
          <div>
            <p className="font-display text-xl">{me.hotel?.name || "HotelOS"}</p>
            <p className="text-xs text-paper/60">{me.full_name}</p>
          </div>
          <nav aria-label={t("menu")} className="flex flex-wrap gap-1 md:flex-col">
            {items.map((item) => (
              <Link
                key={item.href}
                href={item.href}
                aria-current={
                  pathname === item.href ||
                  (item.href !== "/dashboard" && pathname.startsWith(`${item.href}/`))
                    ? "page"
                    : undefined
                }
                className="rounded-md px-3 py-2 text-sm text-paper/75 hover:bg-paper/10 aria-[current=page]:bg-paper/15 aria-[current=page]:text-paper"
              >
                {t(item.key)}
              </Link>
            ))}
          </nav>
          <div className="flex items-center justify-between gap-2 md:mt-auto md:flex-col md:items-start">
            <LanguageSwitcher
              onChange={(locale) =>
                void api.PATCH("/api/v1/auth/me", { body: { preferred_locale: locale } })
              }
            />
            <button type="button" onClick={signOut} className="py-2 text-sm text-paper/75 underline">
              {t("signOut")}
            </button>
          </div>
        </aside>
        <main className="w-full max-w-5xl min-w-0 p-5 md:p-10">{children}</main>
      </div>
    </SessionContext.Provider>
  );
}
