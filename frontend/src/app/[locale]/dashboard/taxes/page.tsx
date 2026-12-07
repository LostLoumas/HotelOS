"use client";

import { useTranslations } from "next-intl";
import { useState } from "react";
import { Resource, type Field, type Row } from "@/components/resource";
import { ConfirmButton, Notice, PageTitle, Tabs } from "@/components/ui";
import { request } from "@/lib/api/client";
import { useMessages } from "@/lib/forms";
import { useDisplay } from "@/lib/format";
import { useSession } from "@/lib/session";
import { useLoad } from "@/lib/use-load";

type Tab = "rates" | "tourist" | "jurisdictions";

export default function TaxesPage() {
  const t = useTranslations("taxes");
  const f = useTranslations("f");
  const r = useTranslations("resource");
  const errors = useTranslations("errors");
  const months = useTranslations("months");
  const { text, day, option, money } = useDisplay();
  const { errorText } = useMessages();
  const { can, me } = useSession();
  const canEdit = can("tax.configure");
  const [tab, setTab] = useState<Tab>("rates");
  const [failure, setFailure] = useState<string>();
  const lookups = useLoad(async () => {
    const [categories, jurisdictions] = await Promise.all(
      ["/tax/categories", "/tax/jurisdictions"].map((path) => request<Row[]>("GET", path)),
    );
    return { categories, jurisdictions };
  }, tab);

  if (!can("tax.view")) return <Notice tone="error">{errors("permission_denied")}</Notice>;

  const categories = (lookups.data?.categories ?? []).map((c) => ({
    value: c.id,
    label: text(c.name),
  }));
  const jurisdictions = (lookups.data?.jurisdictions ?? []).map((j) => ({
    value: j.id,
    label: j.municipality ? `${j.municipality} (${j.country_code})` : String(j.country_code),
  }));
  const label = (options: { value: string; label: string }[], id: unknown) =>
    options.find((o) => o.value === id)?.label ?? "—";

  const jurisdiction: Field = {
    name: "jurisdiction",
    type: "select",
    options: jurisdictions,
    required: true,
  };
  const period: Field[] = [
    { name: "valid_from", type: "date", required: true },
    { name: "valid_to", type: "date", nullable: true, hint: t("openEnded") },
    { name: "note" },
  ];
  const onlyEnd = (fields: Field[]) => (row: Row) =>
    row.verified ? fields.filter((field) => field.name === "valid_to") : fields;
  const validity = {
    label: f("dates"),
    render: (row: Row) =>
      `${day(row.valid_from as string)} – ${row.valid_to ? day(row.valid_to as string) : "…"}`,
  };
  const status = {
    label: f("verified"),
    render: (row: Row) =>
      row.verified ? (
        <span className="text-ok">{t("verified")}</span>
      ) : (
        <span className="text-danger">{t("unverified")}</span>
      ),
  };
  const verify = (base: string) =>
    function verifyAction(row: Row, reload: () => Promise<void>) {
      return can("tax.verify") && !row.verified ? (
      <ConfirmButton
        label={t("verify")}
        confirm={r("confirm")}
        onConfirm={async () => {
          setFailure(undefined);
          try {
            await request("POST", `${base}/${row.id}/verify`);
          } catch (error) {
            setFailure(errorText(error));
          }
          await reload();
        }}
      />
    ) : null;
    };

  const rateFields: Field[] = [
    jurisdiction,
    { name: "category", type: "select", options: categories, required: true },
    { name: "tax_code", required: true },
    { name: "rate", type: "decimal", required: true },
    { name: "exemption_reason" },
    ...period,
  ];
  const touristFields: Field[] = [
    jurisdiction,
    {
      name: "basis",
      type: "select",
      required: true,
      options: ["person_night", "room_night", "percent"].map((v) => ({ value: v, label: option(v) })),
    },
    { name: "amount", type: "decimal", required: true },
    {
      name: "currency",
      type: "select",
      required: true,
      initial: me.hotel?.default_currency,
      options: ["EUR", "AOA"].map((v) => ({ value: v, label: v })),
    },
    { name: "max_nights", type: "number", nullable: true },
    { name: "min_age", type: "number", required: true, initial: 0 },
    {
      name: "months",
      type: "multi",
      numeric: true,
      hint: t("allYear"),
      options: Array.from({ length: 12 }, (_, i) => ({
        value: String(i + 1),
        label: months(String(i + 1)),
      })),
    },
    { name: "vat_category", type: "select", options: categories, nullable: true, hint: t("noVat") },
    ...period,
  ];

  return (
    <>
      <PageTitle>{t("title")}</PageTitle>
      <div className="mb-5">
        <Notice>{t("warning")}</Notice>
      </div>
      <Tabs
        tabs={(["rates", "tourist", "jurisdictions"] as const).map((key) => ({
          key,
          label: t(key),
        }))}
        value={tab}
        onChange={setTab}
      />
      {(failure || lookups.error) && <Notice tone="error">{failure ?? lookups.error}</Notice>}
      {tab === "rates" && (
        <Resource
          path="/tax/rates"
          canEdit={canEdit}
          fields={rateFields}
          editableFields={onlyEnd(rateFields)}
          deletable={(row) => !row.verified}
          actions={verify("/tax/rates")}
          columns={[
            { label: f("category"), render: (row) => label(categories, row.category) },
            { label: f("jurisdiction"), render: (row) => label(jurisdictions, row.jurisdiction) },
            { label: f("rate"), render: (row) => `${row.tax_code} · ${Number(row.rate)}%` },
            validity,
            status,
          ]}
        />
      )}
      {tab === "tourist" && (
        <Resource
          path="/tax/tourist-rules"
          canEdit={canEdit}
          fields={touristFields}
          editableFields={onlyEnd(touristFields)}
          deletable={(row) => !row.verified}
          actions={verify("/tax/tourist-rules")}
          columns={[
            { label: f("jurisdiction"), render: (row) => label(jurisdictions, row.jurisdiction) },
            {
              label: f("amount"),
              render: (row) =>
                row.basis === "percent"
                  ? `${Number(row.amount)}%`
                  : `${money(String(row.amount), String(row.currency))} · ${option(String(row.basis))}`,
            },
            validity,
            status,
          ]}
        />
      )}
      {tab === "jurisdictions" && (
        <Resource
          path="/tax/jurisdictions"
          canEdit={canEdit}
          canUpdate={false}
          canDelete={false}
          fields={[
            { name: "country_code", required: true, initial: me.hotel?.country_code },
            { name: "municipality" },
          ]}
          columns={[
            { label: f("country_code"), render: (row) => String(row.country_code) },
            { label: f("municipality"), render: (row) => String(row.municipality || t("national")) },
          ]}
        />
      )}
    </>
  );
}
