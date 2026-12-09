"use client";

import { useTranslations } from "next-intl";
import { useState } from "react";
import { Figures, usePercent } from "@/components/figures";
import { Button, Card, Input, Notice, PageTitle, Select, Table, Tabs } from "@/components/ui";
import { download, request, type Schemas } from "@/lib/api/client";
import { useMessages } from "@/lib/forms";
import { today, useDisplay } from "@/lib/format";
import { useSession } from "@/lib/session";
import { useLoad } from "@/lib/use-load";

type Tab = "money" | "occupancy" | "operations";
const STATUSES = [
  "pending",
  "awaiting_payment",
  "confirmed",
  "checked_in",
  "checked_out",
  "cancelled",
  "no_show",
];
const EXPORTS = ["charges", "payments", "reservations"] as const;

export default function ReportsPage() {
  const t = useTranslations("reports");
  const errors = useTranslations("errors");
  const f = useTranslations("f");
  const { text, option } = useDisplay();
  const { can } = useSession();
  const { errorText } = useMessages();
  const [filters, setFilters] = useState({
    start: `${today().slice(0, 8)}01`,
    end: today(),
    currency: "",
    category: "",
    status: "",
  });
  const financial = can("analytics.financial");
  const [tab, setTab] = useState<Tab>(financial ? "money" : "occupancy");
  const [failure, setFailure] = useState<string>();
  const categories = useLoad(() => request<Schemas["Category"][]>("GET", "/room-categories"));

  if (!can("analytics.operations"))
    return <Notice tone="error">{errors("permission_denied")}</Notice>;

  const query = new URLSearchParams(
    Object.entries(filters).filter(([, value]) => value),
  ).toString();
  const set = (name: keyof typeof filters) => ({
    value: filters[name],
    onChange: (event: React.ChangeEvent<HTMLInputElement | HTMLSelectElement>) =>
      setFilters({ ...filters, [name]: event.target.value }),
  });

  async function save(report: (typeof EXPORTS)[number]) {
    try {
      await download(
        "GET",
        `/analytics/export?report=${report}&${query}`,
        `${report}-${filters.start}-${filters.end}.csv`,
      );
      setFailure(undefined);
    } catch (caught) {
      setFailure(errorText(caught));
    }
  }

  return (
    <>
      <PageTitle>{t("title")}</PageTitle>
      <div className="mb-5 grid grid-cols-2 gap-3 sm:grid-cols-5">
        <Input label={t("from")} type="date" {...set("start")} />
        <Input label={t("until")} type="date" {...set("end")} />
        <Select label={t("currency")} {...set("currency")}>
          <option value="">{t("all")}</option>
          <option value="EUR">EUR</option>
          <option value="AOA">AOA</option>
        </Select>
        <Select label={t("roomType")} {...set("category")}>
          <option value="">{t("all")}</option>
          {categories.data?.map((category) => (
            <option key={category.id} value={category.id}>
              {text(category.name)}
            </option>
          ))}
        </Select>
        <Select label={f("status")} {...set("status")}>
          <option value="">{t("all")}</option>
          {STATUSES.map((status) => (
            <option key={status} value={status}>
              {option(status)}
            </option>
          ))}
        </Select>
      </div>
      <Tabs
        value={tab}
        onChange={setTab}
        tabs={(["money", "occupancy", "operations"] as const)
          .filter((key) => financial || key !== "money")
          .map((key) => ({ key, label: t(key) }))}
      />
      <div className="flex flex-col gap-6">
        {tab === "money" && <Money query={query} />}
        {tab === "occupancy" && <Occupancy query={query} />}
        {tab === "operations" && <Operations query={query} />}
        {can("reports.export") && (
          <Card title={t("exportTitle")}>
            <p className="mb-4 text-sm text-muted">{t("exportHint")}</p>
            {failure && <Notice tone="error">{failure}</Notice>}
            <div className="flex flex-wrap gap-2">
              {EXPORTS.map((report) => (
                <Button key={report} variant="secondary" onClick={() => void save(report)}>
                  {t(`export_${report}`)}
                </Button>
              ))}
            </div>
          </Card>
        )}
      </div>
    </>
  );
}

function Loading({ error }: { error?: string }) {
  const common = useTranslations("common");
  return error ? (
    <Notice tone="error">{error}</Notice>
  ) : (
    <p className="text-sm text-muted">{common("loading")}</p>
  );
}

function Money({ query }: { query: string }) {
  const t = useTranslations("reports");
  const f = useTranslations("f");
  const { money, option, text } = useDisplay();
  const { data, error } = useLoad(
    () => request<Schemas["Financial"][]>("GET", `/analytics/financial?${query}`),
    query,
  );
  if (error || !data) return <Loading error={error} />;
  return data.map((row) => {
    const amount = (value: string) => money(value, row.currency);
    return (
      <section key={row.currency} className="flex flex-col gap-4">
        <h2 className="text-xl">{row.currency}</h2>
        <Card title={t("revenueTitle")}>
          <Figures
            items={[
              [option("room"), amount(row.revenue.room)],
              [option("service"), amount(row.revenue.service)],
              [option("penalty"), amount(row.revenue.penalty)],
              [option("adjustment"), amount(row.revenue.adjustment)],
              [t("netTotal"), amount(row.revenue.total)],
              [t("tax"), amount(row.tax)],
              [option("tourist_tax"), amount(row.tourist_tax)],
              [t("charged"), amount(row.charged)],
            ]}
          />
        </Card>
        <Card title={t("moneyTitle")}>
          <Figures
            items={[
              [t("received"), amount(row.received)],
              [t("refunded"), amount(row.refunded)],
              [t("netReceived"), amount(row.net_received)],
              ...row.received_by_method.map(
                (m): [string, string] => [option(m.method), amount(m.amount)],
              ),
            ]}
          />
        </Card>
        <Card title={t("owedTitle")}>
          <Figures
            items={[
              [t("owedDeparted"), amount(row.owed.departed)],
              [t("owedInHouse"), amount(row.owed.in_house)],
              [t("owedUpcoming"), amount(row.owed.upcoming)],
              [t("owedCredit"), amount(row.owed.credit)],
            ]}
          />
          <p className="mt-4 text-xs text-muted">{t("owedNote")}</p>
        </Card>
        {row.by_category.length > 0 && (
          <Table head={[t("roomType"), t("roomRevenue")]}>
            {row.by_category.map((item) => (
              <tr key={item.category ?? "none"}>
                <td>{item.category ? text(item.name) : f("other")}</td>
                <td className="tabular-nums">{amount(item.room_revenue)}</td>
              </tr>
            ))}
          </Table>
        )}
      </section>
    );
  });
}

function Occupancy({ query }: { query: string }) {
  const t = useTranslations("reports");
  const { money, option } = useDisplay();
  const percent = usePercent();
  const { can } = useSession();
  const { data, error } = useLoad(
    () => request<Schemas["Performance"]>("GET", `/analytics/performance?${query}`),
    query,
  );
  if (error || !data) return <Loading error={error} />;
  return (
    <>
      <Card>
        <Figures
          items={[
            [t("occupancy"), percent(data.occupancy)],
            [t("soldNights"), data.sold_nights],
            [t("availableNights"), data.available_nights],
            [t("averageStay"), data.average_stay ?? "—"],
            [t("bookings"), data.bookings],
            [t("cancelled"), data.cancelled],
            [t("cancellationRate"), percent(data.cancellation_rate)],
            [option("no_show"), data.no_show],
          ]}
        />
      </Card>
      {can("analytics.financial") && data.currencies.length > 0 && (
        <Table head={[t("currency"), t("roomRevenue"), t("soldNights"), t("adr"), t("revpar")]}>
          {data.currencies.map((row) => (
            <tr key={row.currency}>
              <td>{row.currency}</td>
              <td className="tabular-nums">{money(row.room_revenue, row.currency)}</td>
              <td className="tabular-nums">{row.nights}</td>
              <td className="tabular-nums">{row.adr ? money(row.adr, row.currency) : "—"}</td>
              <td className="tabular-nums">
                {row.revpar ? money(row.revpar, row.currency) : "—"}
              </td>
            </tr>
          ))}
        </Table>
      )}
      {data.sources.length > 0 && (
        <Table head={[t("source"), t("bookings")]}>
          {data.sources.map((row) => (
            <tr key={row.source}>
              <td>{option(row.source)}</td>
              <td className="tabular-nums">{row.bookings}</td>
            </tr>
          ))}
        </Table>
      )}
      <p className="text-xs text-muted">{t("occupancyNote")}</p>
    </>
  );
}

function Operations({ query }: { query: string }) {
  const t = useTranslations("reports");
  const f = useTranslations("f");
  const { option } = useDisplay();
  const { data, error } = useLoad(
    () => request<Schemas["Activity"]>("GET", `/analytics/activity?${query}`),
    query,
  );
  if (error || !data) return <Loading error={error} />;
  return (
    <>
      <Card>
        <Figures
          items={[
            [t("arrivals"), data.arrivals],
            [t("departures"), data.departures],
            [option("no_show"), data.no_shows],
            [t("maintenanceOpened"), data.maintenance_opened],
            [t("maintenanceResolved"), data.maintenance_resolved],
          ]}
        />
      </Card>
      {data.tasks.length > 0 && (
        <Table head={[t("cleaning"), f("status"), t("count")]}>
          {data.tasks.map((row) => (
            <tr key={`${row.type}-${row.status}`}>
              <td>{option(row.type)}</td>
              <td>{option(row.status)}</td>
              <td className="tabular-nums">{row.count}</td>
            </tr>
          ))}
        </Table>
      )}
      {data.maintenance_open.length > 0 && (
        <Table head={[t("maintenanceOpenNow"), t("count")]}>
          {data.maintenance_open.map((row) => (
            <tr key={row.priority}>
              <td>{option(row.priority)}</td>
              <td className="tabular-nums">{row.count}</td>
            </tr>
          ))}
        </Table>
      )}
    </>
  );
}
