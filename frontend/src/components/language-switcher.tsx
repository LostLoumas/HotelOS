"use client";

import { useLocale, useTranslations } from "next-intl";
import { usePathname, useRouter } from "@/i18n/navigation";
import { routing, type Locale } from "@/i18n/routing";

const SHORT: Record<Locale, string> = { "pt-PT": "PT", "pt-AO": "AO", en: "EN" };

export function LanguageSwitcher({ onChange }: { onChange?: (locale: Locale) => void }) {
  const current = useLocale() as Locale;
  const pathname = usePathname();
  const router = useRouter();
  const t = useTranslations("common");
  const names = useTranslations("locales");

  return (
    <div role="group" aria-label={t("language")} className="flex gap-1">
      {routing.locales.map((locale) => (
        <button
          key={locale}
          type="button"
          aria-pressed={locale === current}
          title={names(locale)}
          onClick={() => {
            onChange?.(locale);
            router.replace(pathname + window.location.hash, { locale });
          }}
          className="min-h-8 rounded px-2 text-xs font-medium opacity-70 aria-pressed:bg-bronze aria-pressed:text-surface aria-pressed:opacity-100"
        >
          {SHORT[locale]}
        </button>
      ))}
    </div>
  );
}
