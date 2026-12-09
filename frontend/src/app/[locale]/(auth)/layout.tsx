import { useTranslations } from "next-intl";
import { LanguageSwitcher } from "@/components/language-switcher";

export default function AuthLayout({ children }: { children: React.ReactNode }) {
  const t = useTranslations("app");
  return (
    <div className="grid min-h-dvh lg:grid-cols-[2fr_3fr]">
      <aside className="flex items-center justify-between gap-6 bg-ink px-6 py-5 text-paper lg:flex-col lg:justify-center lg:p-12">
        {/* Brass key tag: the hotel's name plate. */}
        <div className="flex items-center gap-3 rounded-full border border-bronze-soft/40 py-2 pr-6 pl-2 lg:flex-col lg:rounded-t-[5rem] lg:rounded-b-3xl lg:px-10 lg:pt-4 lg:pb-8">
          <span
            aria-hidden
            className="size-5 rounded-full border-2 border-bronze-soft/70 lg:mb-8 lg:size-7"
          />
          <span className="font-display text-xl tracking-wide lg:text-3xl">{t("name")}</span>
        </div>
        <p className="hidden max-w-xs text-center text-sm text-paper/70 lg:block">{t("tagline")}</p>
      </aside>
      <main className="flex flex-col px-6 py-6">
        <div className="self-end">
          <LanguageSwitcher />
        </div>
        <div className="m-auto w-full max-w-sm py-10">{children}</div>
      </main>
    </div>
  );
}
