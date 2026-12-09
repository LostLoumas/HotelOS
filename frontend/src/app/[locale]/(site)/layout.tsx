import type { Metadata } from "next";
import { getLocale, getTranslations } from "next-intl/server";
import { Header } from "@/components/site/header";
import { Link } from "@/i18n/navigation";
import { pick } from "@/lib/content";
import { getSite } from "@/lib/site";

export async function generateMetadata(): Promise<Metadata> {
  const site = await getSite();
  if (!site) return {};
  const locale = await getLocale();
  return {
    title: { default: site.name, template: `%s · ${site.name}` },
    description: pick(site.tagline, locale) || undefined,
    // Search engines are kept out until the hotel opens booking.
    robots: { index: site.booking_open, follow: site.booking_open },
  };
}

export default async function SiteLayout({ children }: { children: React.ReactNode }) {
  const site = await getSite();
  const t = await getTranslations("site.footer");
  // Before setup there is no hotel to show: only the staff entrance.
  if (!site)
    return (
      <main className="mx-auto flex min-h-dvh max-w-sm flex-col items-center justify-center gap-4 p-8">
        <p className="font-display text-3xl">HotelOS</p>
        <Link href="/dashboard" className="underline">
          {t("staff")}
        </Link>
      </main>
    );
  const address = [site.address.line1, site.address.line2, site.address.postal_code, site.address.city]
    .filter(Boolean)
    .join(", ");
  return (
    <div className="flex min-h-dvh flex-col">
      <Header name={site.name} locales={site.enabled_locales} />
      <main className="flex-1">{children}</main>
      <footer className="mt-20 bg-ink text-paper">
        <div className="mx-auto flex max-w-6xl flex-col gap-6 px-5 py-12 text-sm text-paper/80">
          <p className="font-display text-3xl text-paper">{site.name}</p>
          <address className="not-italic">
            {address && <p>{address}</p>}
            {site.phone && (
              <p>
                <a href={`tel:${site.phone.replace(/\s/g, "")}`}>{site.phone}</a>
              </p>
            )}
            {site.email && (
              <p>
                <a href={`mailto:${site.email}`}>{site.email}</a>
              </p>
            )}
          </address>
          <p>{t("checkTimes", { checkIn: site.check_in_time, checkOut: site.check_out_time })}</p>
          <div className="flex flex-wrap gap-5 underline">
            <Link href="/privacy">{t("privacy")}</Link>
            <Link href="/terms">{t("terms")}</Link>
            <Link href="/dashboard" className="sm:ml-auto">
              {t("staff")}
            </Link>
          </div>
        </div>
      </footer>
    </div>
  );
}
