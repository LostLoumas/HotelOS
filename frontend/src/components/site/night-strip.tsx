"use client";

import { useFormatter, useTranslations } from "next-intl";
import { addDays } from "@/lib/format";
import { nightsBetween } from "@/lib/content";

const MARKS = 14;

/** A stay drawn night by night: arrival, one mark per night, departure. */
export function NightStrip({ checkIn, checkOut }: { checkIn: string; checkOut: string }) {
  const t = useTranslations("site.search");
  const format = useFormatter();
  const nights = nightsBetween(checkIn, checkOut);
  if (!(nights > 0)) return null;
  const at = (iso: string) => new Date(`${iso}T12:00:00Z`);

  const end = (iso: string, align: string) => (
    <div className={`flex flex-col ${align}`}>
      <span className="font-display text-4xl leading-none tabular-nums">
        {format.dateTime(at(iso), { day: "numeric", timeZone: "UTC" })}
      </span>
      <span className="text-xs text-current/70">
        {format.dateTime(at(iso), { weekday: "short", month: "short", timeZone: "UTC" })}
      </span>
    </div>
  );

  return (
    <div className="flex items-center gap-3">
      {end(checkIn, "items-start")}
      <div className="flex min-w-0 flex-1 flex-col items-center gap-1">
        <div aria-hidden className="flex w-full items-end justify-center gap-1">
          {Array.from({ length: Math.min(nights, MARKS) }, (_, index) => (
            <span
              key={addDays(checkIn, index)}
              className="h-3 max-w-6 flex-1 rounded-t-full bg-bronze/70"
            />
          ))}
        </div>
        <span className="text-xs text-current/70">{t("nights", { count: nights })}</span>
      </div>
      {end(checkOut, "items-end")}
    </div>
  );
}
