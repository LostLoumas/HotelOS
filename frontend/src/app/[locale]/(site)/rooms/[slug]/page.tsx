import type { Metadata } from "next";
import { getFormatter, getLocale, getTranslations } from "next-intl/server";
import { notFound } from "next/navigation";
import { AvailabilityCalendar } from "@/components/site/availability-calendar";
import { SearchForm } from "@/components/site/search-form";
import { CancellationTerms } from "@/components/site/terms";
import { pick } from "@/lib/content";
import { getRoom, getServices, getSite } from "@/lib/site";

type Props = { params: Promise<{ slug: string }> };

export async function generateMetadata({ params }: Props): Promise<Metadata> {
  const room = await getRoom((await params).slug);
  return room ? { title: pick(room.name, await getLocale()) } : {};
}

export default async function RoomPage({ params }: Props) {
  const site = await getSite();
  const room = site && (await getRoom((await params).slug));
  if (!site || !room) notFound();
  const [services, locale, t, format] = await Promise.all([
    getServices(),
    getLocale(),
    getTranslations("site.room"),
    getFormatter(),
  ]);
  const terms = await getTranslations("site.terms");
  const money = (amount: string, currency: string) =>
    format.number(Number(amount), { style: "currency", currency });
  const [first, ...rest] = room.photos;

  return (
    <article className="mx-auto flex max-w-6xl flex-col gap-10 px-5 pt-8">
      {first && (
        <div className="grid gap-2 sm:grid-cols-3">
          {/* eslint-disable-next-line @next/next/no-img-element */}
          <img
            src={first.url}
            alt={pick(first.alt, locale) || pick(room.name, locale)}
            className="aspect-[3/2] w-full rounded-xl object-cover sm:col-span-3 sm:max-h-[32rem]"
          />
          {rest.map((photo) => (
            // eslint-disable-next-line @next/next/no-img-element
            <img
              key={photo.id}
              src={photo.url}
              alt={pick(photo.alt, locale)}
              loading="lazy"
              className="aspect-[3/2] w-full rounded-lg object-cover"
            />
          ))}
        </div>
      )}
      <header>
        <h1 className="text-5xl">{pick(room.name, locale)}</h1>
        <p className="mt-2 text-muted">
          {t("sleeps", { count: room.max_occupancy })}
          {room.size_m2 ? ` · ${t("size", { size: room.size_m2 })}` : ""}
        </p>
        {room.from_price && (
          <p className="mt-1 font-medium">
            {t("from", { price: money(room.from_price.amount, room.from_price.currency) })}
          </p>
        )}
        <p className="text-sm text-muted">
          {site.prices_include_tax ? t("taxIncluded") : t("taxExcluded")}
        </p>
      </header>

      <div className="grid gap-10 lg:grid-cols-[3fr_2fr]">
        <div className="flex flex-col gap-10">
          <p className="max-w-2xl text-lg whitespace-pre-line">{pick(room.description, locale)}</p>
          {room.beds.length > 0 && (
            <section>
              <h2 className="mb-2 text-2xl">{t("beds")}</h2>
              <p>{room.beds.join(", ")}</p>
            </section>
          )}
          {room.amenities.length > 0 && (
            <section>
              <h2 className="mb-2 text-2xl">{t("amenities")}</h2>
              <ul className="grid gap-x-8 sm:grid-cols-2">
                {room.amenities.map((amenity) => (
                  <li key={amenity.id} className="border-t border-line py-2">
                    {pick(amenity.name, locale)}
                  </li>
                ))}
              </ul>
            </section>
          )}
          <section>
            <h2 className="mb-2 text-2xl">{t("occupancy")}</h2>
            <p>
              {t("occupancyText", {
                adults: room.max_adults,
                children: room.max_children ?? 0,
                total: room.max_occupancy,
              })}
            </p>
          </section>
          {room.rate_terms.length > 0 && (
            <section>
              <h2 className="mb-3 text-2xl">{t("terms")}</h2>
              <div className="flex flex-col gap-4">
                {room.rate_terms.map((rate, index) => (
                  <div key={index} className="border-t border-line pt-3">
                    <h3 className="font-medium">{pick(rate.name, locale)}</h3>
                    <CancellationTerms tiers={rate.cancellation_tiers} currency={site.default_currency} />
                    <p>
                      {rate.deposit_type === "percent"
                        ? terms("depositPercent", { value: Number(rate.deposit_value) })
                        : rate.deposit_type === "nights"
                          ? terms("depositNights", { value: Number(rate.deposit_value) })
                          : rate.deposit_type === "fixed"
                            ? terms("depositFixed", {
                                value: money(rate.deposit_value ?? "0", site.default_currency),
                              })
                            : terms("noDeposit")}
                    </p>
                  </div>
                ))}
              </div>
            </section>
          )}
          {services.length > 0 && (
            <section>
              <h2 className="mb-2 text-2xl">{t("extras")}</h2>
              <ul>
                {services.map((service) => (
                  <li key={service.id} className="flex justify-between gap-4 border-t border-line py-2">
                    <span>{pick(service.name, locale)}</span>
                    <span className="tabular-nums">{money(service.price, service.currency)}</span>
                  </li>
                ))}
              </ul>
            </section>
          )}
        </div>
        <aside className="flex flex-col gap-8">
          <SearchForm today={site.today} open={site.booking_open} />
          {site.booking_open && (
            <section>
              <h2 className="mb-3 text-2xl">{t("calendar")}</h2>
              <AvailabilityCalendar slug={room.slug} today={site.today} />
            </section>
          )}
        </aside>
      </div>
    </article>
  );
}
