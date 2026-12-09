"use client";

import { useTranslations } from "next-intl";
import { Figures, usePercent } from "@/components/figures";
import { Card, Notice } from "@/components/ui";
import { Link } from "@/i18n/navigation";
import { request, type Schemas } from "@/lib/api/client";
import { today, useDisplay } from "@/lib/format";
import { useLoad } from "@/lib/use-load";

export function TodayFigures() {
  const t = useTranslations("reports");
  const { day } = useDisplay();
  const percent = usePercent();
  const { data, error } = useLoad(() =>
    request<Schemas["TodayFigures"]>("GET", "/analytics/operations"),
  );
  if (error) return <Notice tone="error">{error}</Notice>;
  if (!data) return null;
  return (
    <Card title={t("todayTitle", { date: day(data.date) })}>
      <Figures
        items={[
          [t("occupancy"), percent(data.occupancy)],
          [t("occupied"), data.occupied],
          [t("available"), data.available],
          [t("rooms"), data.rooms],
          [t("arrivalsExpected"), data.arrivals_expected],
          [t("arrivalsDone"), data.arrivals_done],
          [t("departuresExpected"), data.departures_expected],
          [t("departuresDone"), data.departures_done],
          [t("pending"), data.pending_reservations],
          [t("outOfOrder"), data.out_of_order],
        ]}
      />
    </Card>
  );
}

export function RevenueFigures() {
  const t = useTranslations("reports");
  const { money } = useDisplay();
  const now = today();
  const { data, error } = useLoad(() =>
    request<Schemas["Financial"][]>("GET", `/analytics/financial?start=${now}&end=${now}`),
  );
  if (error) return <Notice tone="error">{error}</Notice>;
  return data?.map((row) => (
    <Card key={row.currency} title={t("revenueIn", { currency: row.currency })}>
      <Figures
        items={[
          [t("today"), money(row.today, row.currency)],
          [t("month"), money(row.month, row.currency)],
          [t("year"), money(row.year, row.currency)],
          [t("owedTotal"), money(row.owed.total, row.currency)],
        ]}
      />
      <p className="mt-4 text-xs text-muted">
        {t("revenueNote")}{" "}
        <Link href="/dashboard/reports" className="underline">
          {t("title")}
        </Link>
      </p>
    </Card>
  ));
}
