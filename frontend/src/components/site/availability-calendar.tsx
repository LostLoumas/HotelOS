"use client";

import { useFormatter, useTranslations } from "next-intl";
import { useState } from "react";
import { Button, Notice } from "@/components/ui";
import { request, type Schemas } from "@/lib/api/client";
import { addDays } from "@/lib/format";
import { useLoad } from "@/lib/use-load";

const DAYS = 28;

/** Four weeks of nights, Monday first, with the lowest price of each. */
export function AvailabilityCalendar({ slug, today }: { slug: string; today: string }) {
  const t = useTranslations("site.room");
  const format = useFormatter();
  const [page, setPage] = useState(0);
  const start = addDays(today, page * DAYS);
  const { data, error } = useLoad(
    () =>
      request<Schemas["Day"][]>(
        "GET",
        `/public/room-categories/${slug}/calendar?start=${start}&days=${DAYS}`,
      ),
    start,
  );
  const at = (iso: string) => new Date(`${iso}T12:00:00Z`);
  const offset = (at(start).getUTCDay() + 6) % 7;

  return (
    <div className="flex flex-col gap-3">
      {error && <Notice tone="error">{error}</Notice>}
      <ul className="grid grid-cols-7 gap-1 text-center">
        {Array.from({ length: offset }, (_, i) => (
          <li key={i} aria-hidden />
        ))}
        {data?.map((day) => (
          <li
            key={day.date}
            className={`rounded-md border px-0.5 py-2 ${day.available ? "border-line bg-surface" : "border-transparent text-muted/60"}`}
          >
            <span className="block text-xs">
              {format.dateTime(at(day.date), { day: "numeric", month: "short", timeZone: "UTC" })}
            </span>
            <span className="block text-xs font-medium tabular-nums">
              {day.available && day.price && day.currency
                ? format.number(Number(day.price), {
                    style: "currency",
                    currency: day.currency,
                    maximumFractionDigits: 0,
                  })
                : t("full")}
            </span>
          </li>
        ))}
      </ul>
      <div className="flex justify-between">
        <Button variant="secondary" disabled={page === 0} onClick={() => setPage(page - 1)}>
          {t("previous")}
        </Button>
        <Button variant="secondary" disabled={page >= 12} onClick={() => setPage(page + 1)}>
          {t("next")}
        </Button>
      </div>
    </div>
  );
}
