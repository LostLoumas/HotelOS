"use client";

import { useFormatter, useTranslations } from "next-intl";
import { useState } from "react";
import { Card, Input, Notice, PageTitle, Table, Tabs } from "@/components/ui";
import { Link } from "@/i18n/navigation";
import { request, type Schemas } from "@/lib/api/client";
import { useDisplay, today } from "@/lib/format";
import { useSession } from "@/lib/session";
import { useLoad } from "@/lib/use-load";

type CurrencyReport = {
  currency: string;
  taxes: { tax_code: string; tax_rate: string; net: string; tax: string }[];
  series: { type: string; series: string; count: number; gross: string }[];
  tourist_tax: string;
  not_invoiced: string;
  folios_without_document: { reservation: string; reference: string }[];
};

export default function InvoicesPage() {
  const t = useTranslations("money.documents");
  const errors = useTranslations("errors");
  const { can } = useSession();
  const [tab, setTab] = useState<"list" | "report">("list");
  if (!can("invoices.view")) return <Notice tone="error">{errors("permission_denied")}</Notice>;
  const tabs = ["list", ...(can("finance.view") ? ["report"] : [])] as ("list" | "report")[];
  return (
    <>
      <PageTitle>{t("title")}</PageTitle>
      <Tabs tabs={tabs.map((key) => ({ key, label: t(key) }))} value={tab} onChange={setTab} />
      {tab === "list" ? <Documents /> : <Report />}
    </>
  );
}

function Documents() {
  const f = useTranslations("f");
  const resource = useTranslations("resource");
  const format = useFormatter();
  const { money, option } = useDisplay();
  const { data, error } = useLoad(
    () =>
      request<{ results: Schemas["Document"][] }>("GET", "/fiscal-documents?page_size=200"),
    "documents",
  );
  if (error) return <Notice tone="error">{error}</Notice>;
  if (data?.results.length === 0) return <p className="text-muted">{resource("empty")}</p>;
  return (
    <Table head={[f("date"), f("document"), f("booking"), f("full_name"), f("gross"), f("status")]}>
      {data?.results.map((document) => (
        <tr key={document.id}>
          <td>{format.dateTime(new Date(document.created_at), { dateStyle: "medium" })}</td>
          <td>
            {document.provider_number || "—"}
            <span className="block text-xs text-muted">{option(document.type ?? "invoice")}</span>
          </td>
          <td>
            <Link href={`/dashboard/reservations/${document.reservation}`} className="underline">
              {document.reservation_reference}
            </Link>
          </td>
          <td>{(document.customer as { name?: string }).name}</td>
          <td className="tabular-nums">{money(document.gross, document.currency)}</td>
          <td>{option(document.status ?? "")}</td>
        </tr>
      ))}
    </Table>
  );
}

function Report() {
  const t = useTranslations("money.documents");
  const f = useTranslations("f");
  const { money, option } = useDisplay();
  const [start, setStart] = useState(() => `${today().slice(0, 7)}-01`);
  const [end, setEnd] = useState(today);
  const query = `start=${start}&end=${end}`;
  const { data, error } = useLoad(
    () => request<CurrencyReport[]>("GET", `/fiscal/report?${query}`),
    query,
  );
  return (
    <div className="flex flex-col gap-5">
      <div className="flex flex-wrap gap-4">
        <Input label={f("start_date")} type="date" value={start} onChange={(e) => setStart(e.target.value)} />
        <Input label={f("end_date")} type="date" value={end} onChange={(e) => setEnd(e.target.value)} />
      </div>
      <p className="text-sm text-muted">{t("saft")}</p>
      {error && <Notice tone="error">{error}</Notice>}
      {data?.map((row) => (
        // One card per currency: amounts in different currencies are never added together.
        <Card key={row.currency} title={row.currency}>
          <dl className="mb-4 grid gap-3 text-sm sm:grid-cols-2">
            <div>
              <dt className="text-muted">{t("tourist")}</dt>
              <dd className="font-medium">{money(row.tourist_tax, row.currency)}</dd>
            </div>
            <div>
              <dt className="text-muted">{t("open")}</dt>
              <dd className="font-medium">{money(row.not_invoiced, row.currency)}</dd>
            </div>
          </dl>
          {row.taxes.length > 0 && (
            <>
              <h3 className="mb-2 text-lg">{t("taxes")}</h3>
              <Table head={[f("tax_code"), t("rate"), t("net"), t("tax")]}>
                {row.taxes.map((tax) => (
                  <tr key={`${tax.tax_code}-${tax.tax_rate}`}>
                    <td>{tax.tax_code || "—"}</td>
                    <td>{tax.tax_rate}%</td>
                    <td className="tabular-nums">{money(tax.net, row.currency)}</td>
                    <td className="tabular-nums">{money(tax.tax, row.currency)}</td>
                  </tr>
                ))}
              </Table>
              <h3 className="mt-4 mb-2 text-lg">{t("series")}</h3>
              <Table head={[f("type"), f("series"), t("count"), f("gross")]}>
                {row.series.map((item) => (
                  <tr key={`${item.type}-${item.series}`}>
                    <td>{option(item.type)}</td>
                    <td>{item.series || "—"}</td>
                    <td>{item.count}</td>
                    <td className="tabular-nums">{money(item.gross, row.currency)}</td>
                  </tr>
                ))}
              </Table>
            </>
          )}
          {row.folios_without_document.length > 0 && (
            <>
              <h3 className="mt-4 mb-2 text-lg">{t("without")}</h3>
              <ul className="flex flex-wrap gap-3 text-sm">
                {row.folios_without_document.map((folio) => (
                  <li key={folio.reference}>
                    <Link href={`/dashboard/reservations/${folio.reservation}`} className="underline">
                      {folio.reference}
                    </Link>
                  </li>
                ))}
              </ul>
            </>
          )}
        </Card>
      ))}
    </div>
  );
}
