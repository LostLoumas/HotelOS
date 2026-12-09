import { getLocale, getTranslations } from "next-intl/server";
import { pick } from "@/lib/content";
import { getSite } from "@/lib/site";

export async function Legal({ field }: { field: "privacy_policy" | "terms" }) {
  const site = await getSite();
  const t = await getTranslations("site");
  const text = pick(site?.[field], await getLocale());
  return (
    <article className="mx-auto max-w-2xl px-5 pt-12">
      <h1 className="mb-6 text-4xl">{t(field === "terms" ? "footer.terms" : "footer.privacy")}</h1>
      <p className="whitespace-pre-line">{text || t("legal.empty")}</p>
    </article>
  );
}
