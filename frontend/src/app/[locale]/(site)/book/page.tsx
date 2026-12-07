import { getTranslations } from "next-intl/server";
import { BookingFlow } from "@/components/site/booking-flow";
import { getServices, getSite } from "@/lib/site";

export async function generateMetadata() {
  const t = await getTranslations("site.flow");
  return { title: t("title") };
}

export default async function Book() {
  const site = await getSite();
  if (!site) return null;
  const t = await getTranslations("site.search");
  return (
    <div className="mx-auto max-w-3xl px-5 pt-8">
      {site.booking_open ? (
        <BookingFlow today={site.today} services={await getServices()} />
      ) : (
        <p className="pt-8 text-lg">{t("closed")}</p>
      )}
    </div>
  );
}
