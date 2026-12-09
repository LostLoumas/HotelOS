"use client";

import { useTranslations } from "next-intl";
import { LanguageSwitcher } from "@/components/language-switcher";
import { Link, usePathname } from "@/i18n/navigation";

export function Header({ name, locales }: { name: string; locales: string[] }) {
  const t = useTranslations("site.nav");
  const pathname = usePathname();
  const link = (href: string, label: string) => (
    <Link
      href={href}
      aria-current={pathname.startsWith(href) ? "page" : undefined}
      className="py-2 text-sm underline-offset-8 hover:underline aria-[current=page]:underline"
    >
      {label}
    </Link>
  );
  return (
    <header className="border-b border-line bg-paper">
      <div className="mx-auto flex max-w-6xl flex-wrap items-center gap-x-6 gap-y-1 px-5 py-3">
        <Link href="/" className="mr-auto font-display text-2xl">
          {name}
        </Link>
        <LanguageSwitcher only={locales} />
        <nav aria-label={t("menu")} className="flex w-full items-center gap-5 sm:w-auto">
          {link("/rooms", t("rooms"))}
          {link("/booking", t("myBooking"))}
          <Link
            href="/book"
            className="ml-auto rounded-md bg-ink px-5 py-2 text-sm font-medium text-paper"
          >
            {t("book")}
          </Link>
        </nav>
      </div>
    </header>
  );
}
