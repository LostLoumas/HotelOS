"use client";

import { useFormatter, useTranslations } from "next-intl";
import { useState } from "react";
import { Button, Notice, PageTitle } from "@/components/ui";
import { Link } from "@/i18n/navigation";
import { request, type Schemas } from "@/lib/api/client";
import { addDays } from "@/lib/format";
import { useSession } from "@/lib/session";
import { useLoad } from "@/lib/use-load";

const DAYS = 14;

export default function CalendarPage() {
  const t = useTranslations("calendar");
  const common = useTranslations("common");
  const errors = useTranslations("errors");
  const format = useFormatter();
  const { can } = useSession();
  const [start, setStart] = useState("");
  const { data, error } = useLoad(
    () =>
      request<Schemas["Calendar"]>(
        "GET",
        `/calendar?days=${DAYS}${start ? `&start=${start}` : ""}`,
      ),
    start,
  );

  if (!can("reservations.view"))
    return <Notice tone="error">{errors("permission_denied")}</Notice>;

  const days = data ? Array.from({ length: DAYS }, (_, i) => addDays(data.start, i)) : [];
  const column = (iso: string) =>
    Math.round((Date.parse(iso) - Date.parse(data!.start)) / 86_400_000);
  const columns = { gridTemplateColumns: `6rem repeat(${DAYS}, minmax(3.25rem, 1fr))` };
  const tone = (entry: Schemas["CalendarEntry"]) =>
    entry.kind === "block"
      ? "bg-ink text-paper"
      : entry.kind === "hold" || entry.status !== "confirmed"
        ? "border border-dashed border-bronze bg-bronze-soft text-ink"
        : "bg-bronze text-surface";

  return (
    <>
      <PageTitle>{t("title")}</PageTitle>
      <div className="mb-4 flex flex-wrap gap-2">
        <Button variant="secondary" onClick={() => data && setStart(addDays(data.start, -7))}>
          {t("earlier")}
        </Button>
        <Button variant="secondary" onClick={() => setStart("")}>
          {t("today")}
        </Button>
        <Button variant="secondary" onClick={() => data && setStart(addDays(data.start, 7))}>
          {t("later")}
        </Button>
      </div>
      {error && <Notice tone="error">{error}</Notice>}
      {!data ? (
        !error && <p className="text-sm text-muted">{common("loading")}</p>
      ) : data.rooms.length === 0 ? (
        <p className="text-sm text-muted">{t("noRooms")}</p>
      ) : (
        <div className="overflow-x-auto rounded-xl border border-line bg-surface text-xs">
          <div className="min-w-max">
            <div className="grid border-b border-line text-muted" style={columns}>
              <span className="sticky left-0 z-10 bg-surface px-3 py-2">{t("room")}</span>
              {days.map((iso) => (
                <span
                  key={iso}
                  className={`border-l border-line py-2 text-center ${iso === data.today ? "bg-bronze-soft font-semibold text-ink" : ""}`}
                >
                  {format.dateTime(new Date(`${iso}T12:00:00Z`), {
                    day: "numeric",
                    month: "short",
                    timeZone: "UTC",
                  })}
                </span>
              ))}
            </div>
            {data.rooms.map((room) => (
              <div
                key={room.id}
                className="grid grid-rows-[2.75rem] border-b border-line last:border-0"
                style={columns}
              >
                <span className="sticky left-0 z-10 col-start-1 row-start-1 bg-surface px-3 py-1">
                  <strong className="block text-sm">{room.number}</strong>
                  <span className="text-muted">
                    {room.service_state === "out_of_service" ? t("outOfService") : room.category}
                  </span>
                </span>
                {days.map((iso, i) => (
                  <span
                    key={iso}
                    className="row-start-1 border-l border-line"
                    style={{ gridColumn: i + 2 }}
                  />
                ))}
                {data.entries
                  .filter((entry) => entry.room === room.id)
                  .map((entry) => {
                    const from = Math.max(column(entry.start), 0);
                    const to = Math.min(column(entry.end), DAYS);
                    const style = { gridColumn: `${from + 2} / ${to + 2}` };
                    const className = `row-start-1 m-1 truncate rounded px-2 py-2 ${tone(entry)}`;
                    const text = entry.label || t("hold");
                    return entry.reservation_id ? (
                      <Link
                        key={`${entry.start}-${entry.kind}`}
                        href={`/dashboard/reservations/${entry.reservation_id}`}
                        className={className}
                        style={style}
                        title={text}
                      >
                        {text}
                      </Link>
                    ) : (
                      <span
                        key={`${entry.start}-${entry.kind}`}
                        className={className}
                        style={style}
                        title={text}
                      >
                        {text}
                      </span>
                    );
                  })}
              </div>
            ))}
          </div>
        </div>
      )}
      <ul className="mt-3 flex flex-wrap gap-4 text-xs text-muted">
        {(
          [
            ["bg-bronze", "legendConfirmed"],
            ["border border-dashed border-bronze bg-bronze-soft", "legendPending"],
            ["bg-ink", "legendBlock"],
          ] as const
        ).map(([className, key]) => (
          <li key={key} className="flex items-center gap-2">
            <span className={`inline-block size-3 rounded-sm ${className}`} />
            {t(key)}
          </li>
        ))}
      </ul>
    </>
  );
}
