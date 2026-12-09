import { getLocale, getTranslations } from "next-intl/server";
import { Reveal } from "@/components/site/reveal";
import { RoomCard } from "@/components/site/room-card";
import { SearchForm } from "@/components/site/search-form";
import { Link } from "@/i18n/navigation";
import { pick } from "@/lib/content";
import { getRooms, getServices, getSite } from "@/lib/site";

const section = "mx-auto w-full max-w-6xl px-5 pt-20";

export default async function Home() {
  const site = await getSite();
  if (!site) return null;
  const [rooms, services, locale, t, format] = await Promise.all([
    getRooms(),
    getServices(),
    getLocale(),
    getTranslations("site.home"),
    getTranslations("site.room"),
  ]);
  const hero = site.photos.find((photo) => photo.is_hero);
  const gallery = site.photos.filter((photo) => photo !== hero);
  const tagline = pick(site.tagline, locale);
  const description = pick(site.description, locale);
  const dining = pick(site.dining, locale);
  const location = pick(site.location, locale);

  return (
    <>
      <section className="relative isolate bg-ink text-paper">
        {hero && (
          <>
            {/* eslint-disable-next-line @next/next/no-img-element */}
            <img
              src={hero.url}
              alt={pick(hero.alt, locale)}
              className="absolute inset-0 -z-10 size-full object-cover"
            />
            <div className="absolute inset-0 -z-10 bg-linear-to-t from-ink via-ink/40 to-ink/10" />
          </>
        )}
        <div className="mx-auto flex min-h-[55vh] max-w-6xl flex-col justify-end gap-4 px-5 pt-24 pb-24">
          <h1 className="text-5xl leading-[1.05] sm:text-7xl">{site.name}</h1>
          {tagline && <p className="max-w-xl text-lg text-paper/90">{tagline}</p>}
        </div>
      </section>
      <div className="relative mx-auto -mt-12 max-w-4xl px-5">
        <SearchForm today={site.today} open={site.booking_open} />
      </div>

      {description && (
        <Reveal className={section}>
          <h2 className="sr-only">{t("about")}</h2>
          <p className="mx-auto max-w-3xl text-center font-display text-2xl leading-relaxed whitespace-pre-line sm:text-3xl">
            {description}
          </p>
        </Reveal>
      )}

      {rooms.length > 0 && (
        <section className={section}>
          <div className="mb-8 flex flex-wrap items-baseline justify-between gap-3">
            <h2 className="text-4xl">{t("rooms")}</h2>
            <Link href="/rooms" className="text-sm underline">
              {t("allRooms")}
            </Link>
          </div>
          <div className="flex flex-col gap-14">
            {rooms.slice(0, 3).map((room, index) => (
              <Reveal key={room.id}>
                <RoomCard room={room} flip={index % 2 === 1} />
              </Reveal>
            ))}
          </div>
        </section>
      )}

      {site.amenities.length > 0 && (
        <Reveal className={section}>
          <h2 className="mb-6 text-4xl">{t("amenities")}</h2>
          <ul className="grid gap-x-8 sm:grid-cols-2 lg:grid-cols-4">
            {site.amenities.map((amenity) => (
              <li key={amenity.id} className="border-t border-line py-3">
                {pick(amenity.name, locale)}
              </li>
            ))}
          </ul>
        </Reveal>
      )}

      {(dining || services.length > 0) && (
        <Reveal className={`${section} grid gap-8 md:grid-cols-2`}>
          <div>
            <h2 className="mb-4 text-4xl">{t("dining")}</h2>
            <p className="whitespace-pre-line">{dining}</p>
          </div>
          {services.length > 0 && (
            <ul className="self-end">
              {services.map((service) => (
                <li key={service.id} className="flex justify-between gap-4 border-t border-line py-3">
                  <span>{pick(service.name, locale)}</span>
                  <ServicePrice price={service.price} currency={service.currency} />
                </li>
              ))}
            </ul>
          )}
        </Reveal>
      )}

      {gallery.length > 0 && (
        <section className={section}>
          <h2 className="mb-6 text-4xl">{t("gallery")}</h2>
          <div className="gap-3 sm:columns-2 lg:columns-3">
            {gallery.map((photo) => (
              // eslint-disable-next-line @next/next/no-img-element
              <img
                key={photo.id}
                src={photo.url}
                alt={pick(photo.alt, locale)}
                loading="lazy"
                className="mb-3 w-full rounded-lg"
              />
            ))}
          </div>
        </section>
      )}

      {site.testimonials.length > 0 && (
        <section className={section}>
          <h2 className="mb-8 text-4xl">{t("testimonials")}</h2>
          <div className="grid gap-10 md:grid-cols-2">
            {site.testimonials.map((item) => (
              <figure key={item.id}>
                <blockquote className="font-display text-2xl leading-snug">
                  “{pick(item.quote, locale)}”
                </blockquote>
                <figcaption className="mt-3 text-sm text-muted">
                  {[item.author, item.source].filter(Boolean).join(" · ")}
                </figcaption>
              </figure>
            ))}
          </div>
        </section>
      )}

      <section className={`${section} grid gap-8 md:grid-cols-2`}>
        <div>
          <h2 className="mb-4 text-4xl">{t("location")}</h2>
          <p>{[site.address.line1, site.address.city].filter(Boolean).join(", ")}</p>
          {location && <p className="mt-3 whitespace-pre-line">{location}</p>}
          {site.map_url && (
            <a href={site.map_url} target="_blank" rel="noreferrer" className="mt-3 inline-block underline">
              {t("map")}
            </a>
          )}
        </div>
        <div>
          <h2 className="mb-4 text-4xl">{t("contact")}</h2>
          {site.phone && (
            <p className="text-2xl">
              <a href={`tel:${site.phone.replace(/\s/g, "")}`}>{site.phone}</a>
            </p>
          )}
          {site.email && (
            <p>
              <a href={`mailto:${site.email}`} className="underline">
                {site.email}
              </a>
            </p>
          )}
          <p className="mt-3 text-sm text-muted">
            {site.prices_include_tax ? format("taxIncluded") : format("taxExcluded")}
          </p>
        </div>
      </section>
    </>
  );
}

async function ServicePrice({ price, currency }: { price: string; currency: string }) {
  const { getFormatter } = await import("next-intl/server");
  const format = await getFormatter();
  return (
    <span className="tabular-nums">
      {format.number(Number(price), { style: "currency", currency })}
    </span>
  );
}
