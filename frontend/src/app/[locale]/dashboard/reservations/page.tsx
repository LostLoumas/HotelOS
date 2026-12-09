"use client";

import { useTranslations } from "next-intl";
import { useEffect, useState } from "react";
import { Input, Notice, PageTitle, Select, Table } from "@/components/ui";
import { Link } from "@/i18n/navigation";
import { request, type Schemas } from "@/lib/api/client";
import { useDisplay } from "@/lib/format";
import { useSession } from "@/lib/session";
import { useLoad } from "@/lib/use-load";

const STATUSES = [
  "pending",
  "awaiting_payment",
  "confirmed",
  "checked_in",
  "checked_out",
  "cancelled",
  "no_show",
];

export default function ReservationsPage() {
  const t = useTranslations("reservations");
  const common = useTranslations("common");
  const errors = useTranslations("errors");
  const { money, day, option } = useDisplay();
  const { can } = useSession();
  const [term, setTerm] = useState("");
  const [query, setQuery] = useState("");
  const [status, setStatus] = useState("");
  useEffect(() => {
    const timer = setTimeout(() => setQuery(term), 300);
    return () => clearTimeout(timer);
  }, [term]);
  const search = new URLSearchParams({ q: query, status }).toString();
  const { data, error } = useLoad(
    () =>
      request<{ next: string | null; results: Schemas["ReservationSummary"][] }>(
        "GET",
        `/reservations?${search}`,
      ),
    search,
  );

  if (!can("reservations.view"))
    return <Notice tone="error">{errors("permission_denied")}</Notice>;

  return (
    <>
      <div className="flex flex-wrap items-start justify-between gap-3">
        <PageTitle>{t("title")}</PageTitle>
        {can("reservations.create") && (
          <Link
            href="/dashboard/reservations/new"
            className="inline-flex min-h-10 items-center rounded-md bg-bronze px-4 text-sm font-medium text-surface hover:bg-bronze-dark"
          >
            {t("new")}
          </Link>
        )}
      </div>
      <div className="mb-4 grid gap-4 sm:grid-cols-[2fr_1fr]">
        <Input label={t("search")} type="search" value={term} onChange={(e) => setTerm(e.target.value)} />
        <Select label={t("status")} value={status} onChange={(e) => setStatus(e.target.value)}>
          <option value="">{t("allStatuses")}</option>
          {STATUSES.map((code) => (
            <option key={code} value={code}>
              {option(code)}
            </option>
          ))}
        </Select>
      </div>
      {error && <Notice tone="error">{error}</Notice>}
      {!data ? (
        !error && <p className="text-sm text-muted">{common("loading")}</p>
      ) : data.results.length === 0 ? (
        <p className="text-sm text-muted">{t("empty")}</p>
      ) : (
        <Table head={[t("reference"), t("guest"), t("stay"), t("status"), t("total")]}>
          {data.results.map((item) => (
            <tr key={item.id}>
              <td className="whitespace-nowrap">
                <Link href={`/dashboard/reservations/${item.id}`} className="font-medium underline">
                  {item.reference}
                </Link>
              </td>
              <td>{item.guest_name}</td>
              <td>
                {day(item.check_in)} – {day(item.check_out)}
              </td>
              <td>{option(item.status ?? "")}</td>
              <td className="whitespace-nowrap">{money(item.total, item.currency ?? "EUR")}</td>
            </tr>
          ))}
        </Table>
      )}
      {data?.next && <p className="mt-3 text-sm text-muted">{t("more")}</p>}
    </>
  );
}
