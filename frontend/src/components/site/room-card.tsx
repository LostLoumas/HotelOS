import { getFormatter, getLocale, getTranslations } from "next-intl/server";
import { Link } from "@/i18n/navigation";
import type { Schemas } from "@/lib/api/client";
import { pick } from "@/lib/content";

export async function RoomCard({
  room,
  flip = false,
}: {
  room: Schemas["PublicCategory"];
  /** Photo on the right, to alternate down the page. */
  flip?: boolean;
}) {
  const t = await getTranslations("site.room");
  const locale = await getLocale();
  const format = await getFormatter();
  const photo = room.photos[0];
  return (
    <article className="grid gap-5 md:grid-cols-[3fr_2fr] md:items-center md:gap-10">
      <Link href={`/rooms/${room.slug}`} tabIndex={-1} aria-hidden className={flip ? "block md:order-last" : "block"}>
        {photo ? (
          // eslint-disable-next-line @next/next/no-img-element
          <img
            src={photo.url}
            alt=""
            loading="lazy"
            className="aspect-[3/2] w-full rounded-xl object-cover"
          />
        ) : (
          <div className="aspect-[3/2] w-full rounded-xl bg-bronze-soft" />
        )}
      </Link>
      <div className="flex flex-col items-start gap-3">
        <h3 className="font-display text-3xl">{pick(room.name, locale)}</h3>
        <p className="text-sm text-muted">
          {t("sleeps", { count: room.max_occupancy })}
          {room.size_m2 ? ` · ${t("size", { size: room.size_m2 })}` : ""}
          {room.beds.length ? ` · ${room.beds.join(", ")}` : ""}
        </p>
        <p className="line-clamp-4">{pick(room.description, locale)}</p>
        {room.from_price && (
          <p className="font-medium">
            {t("from", {
              price: format.number(Number(room.from_price.amount), {
                style: "currency",
                currency: room.from_price.currency,
              }),
            })}
          </p>
        )}
        <Link
          href={`/rooms/${room.slug}`}
          className="inline-flex min-h-10 items-center rounded-md border border-ink px-5 text-sm font-medium"
        >
          {t("view")}
        </Link>
      </div>
    </article>
  );
}
