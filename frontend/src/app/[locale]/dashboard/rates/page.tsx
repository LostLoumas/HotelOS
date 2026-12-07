"use client";

import { useTranslations } from "next-intl";
import { useState } from "react";
import { Resource, type Field, type Row } from "@/components/resource";
import { Notice, PageTitle, Tabs } from "@/components/ui";
import { request } from "@/lib/api/client";
import { useDisplay } from "@/lib/format";
import { useSession } from "@/lib/session";
import { useLoad } from "@/lib/use-load";

const TABS = [
  "plans",
  "prices",
  "fees",
  "discounts",
  "promotions",
  "cancellation",
  "deposits",
  "services",
] as const;

const KINDS = ["standard", "seasonal", "weekend", "event", "promo"];
const SERVICE_KINDS = [
  "breakfast",
  "restaurant",
  "laundry",
  "transfer",
  "parking",
  "spa",
  "room_service",
  "extra_bed",
  "tour",
  "other",
];
const BASES = ["per_stay", "per_night", "per_person", "per_person_night", "per_unit"];

export default function RatesPage() {
  const t = useTranslations("rates");
  const f = useTranslations("f");
  const days = useTranslations("weekdays");
  const common = useTranslations("common");
  const errors = useTranslations("errors");
  const { text, money, day, option } = useDisplay();
  const { can, me } = useSession();
  const canEdit = can("rates.manage");
  const [tab, setTab] = useState<(typeof TABS)[number]>("plans");
  const lookups = useLoad(async () => {
    const [categories, plans, cancellation, deposits, taxCategories] = await Promise.all(
      [
        "/room-categories",
        "/rate-plans",
        "/cancellation-policies",
        "/deposit-policies",
        "/tax/categories",
      ].map((path) => request<Row[]>("GET", path)),
    );
    return { categories, plans, cancellation, deposits, taxCategories };
  }, tab);

  if (!can("rates.view")) return <Notice tone="error">{errors("permission_denied")}</Notice>;

  const choose = (values: readonly string[]) => values.map((v) => ({ value: v, label: option(v) }));
  const named = (rows?: Row[]) => (rows ?? []).map((r) => ({ value: r.id, label: text(r.name) }));
  const coded = (rows?: Row[]) =>
    (rows ?? []).map((r) => ({ value: r.id, label: String(r.code) }));
  const label = (options: { value: string; label: string }[], id: unknown) =>
    options.find((o) => o.value === id)?.label ?? "—";

  const plans = coded(lookups.data?.plans);
  const categories = coded(lookups.data?.categories);
  const taxCategories = named(lookups.data?.taxCategories);
  const planCurrency = (id: unknown) =>
    String(lookups.data?.plans.find((p) => p.id === id)?.currency ?? me.hotel?.default_currency);
  const currency: Field = {
    name: "currency",
    type: "select",
    required: true,
    initial: me.hotel?.default_currency,
    options: ["EUR", "AOA"].map((v) => ({ value: v, label: v })),
  };
  const planField: Field = { name: "rate_plan", type: "select", options: plans, required: true };
  const planColumn = { label: f("rate_plan"), render: (r: Row) => label(plans, r.rate_plan) };

  return (
    <>
      <PageTitle>{t("title")}</PageTitle>
      <Tabs
        tabs={TABS.filter((key) => key !== "services" || can("services.view")).map((key) => ({
          key,
          label: t(key),
        }))}
        value={tab}
        onChange={setTab}
      />
      {lookups.error && <Notice tone="error">{lookups.error}</Notice>}
      {tab === "plans" && (
        <Resource
          path="/rate-plans"
          canEdit={canEdit}
          canDelete={false}
          fields={[
            { name: "code", required: true },
            { name: "name", type: "i18n", required: true },
            currency,
            {
              name: "cancellation_policy",
              type: "select",
              options: named(lookups.data?.cancellation),
              required: true,
              hint: t("policyFirst"),
            },
            {
              name: "deposit_policy",
              type: "select",
              options: named(lookups.data?.deposits),
              nullable: true,
            },
            { name: "min_stay", type: "number", required: true, initial: 1 },
            { name: "max_stay", type: "number", nullable: true },
            { name: "is_public", type: "checkbox", initial: true },
            { name: "is_active", type: "checkbox", initial: true },
          ]}
          columns={[
            { label: f("code"), render: (r) => <strong>{String(r.code)}</strong> },
            { label: f("name"), render: (r) => text(r.name) },
            { label: f("currency"), render: (r) => String(r.currency) },
            { label: f("is_active"), render: (r) => common(r.is_active ? "yes" : "no") },
          ]}
        />
      )}
      {tab === "prices" && (
        <Resource
          path="/rate-rules"
          canEdit={canEdit}
          fields={[
            planField,
            { name: "category", type: "select", options: categories, required: true },
            { name: "kind", type: "select", options: choose(KINDS), required: true, initial: "standard" },
            { name: "nightly_price", type: "decimal", required: true },
            { name: "start_date", type: "date", nullable: true, hint: t("openDates") },
            { name: "end_date", type: "date", nullable: true, hint: t("lastNight") },
            {
              name: "weekdays",
              type: "multi",
              numeric: true,
              hint: t("noneMeansAll"),
              options: [1, 2, 3, 4, 5, 6, 7].map((n) => ({ value: String(n), label: days(String(n)) })),
            },
            { name: "priority", type: "number", required: true, initial: 0, hint: t("priorityHint") },
            { name: "closed_to_arrival", type: "checkbox" },
          ]}
          columns={[
            planColumn,
            { label: f("category"), render: (r) => label(categories, r.category) },
            { label: f("kind"), render: (r) => option(String(r.kind)) },
            {
              label: f("dates"),
              render: (r) =>
                r.start_date || r.end_date
                  ? `${day(r.start_date as string)} – ${day(r.end_date as string)}`
                  : t("always"),
            },
            {
              label: f("nightly_price"),
              render: (r) => money(String(r.nightly_price), planCurrency(r.rate_plan)),
            },
            { label: f("priority"), render: (r) => String(r.priority) },
          ]}
        />
      )}
      {tab === "fees" && (
        <Resource
          path="/occupancy-fees"
          canEdit={canEdit}
          fields={[
            planField,
            { name: "guest_type", type: "select", options: choose(["adult", "child"]), required: true },
            { name: "age_from", type: "number", required: true, initial: 0 },
            { name: "age_to", type: "number", required: true, initial: 17 },
            { name: "amount", type: "decimal", required: true, hint: t("perNight") },
          ]}
          columns={[
            planColumn,
            { label: f("guest_type"), render: (r) => option(String(r.guest_type)) },
            {
              label: f("ages"),
              render: (r) => (r.guest_type === "child" ? `${r.age_from}–${r.age_to}` : "—"),
            },
            { label: f("amount"), render: (r) => money(String(r.amount), planCurrency(r.rate_plan)) },
          ]}
        />
      )}
      {tab === "discounts" && (
        <Resource
          path="/length-discounts"
          canEdit={canEdit}
          fields={[
            planField,
            { name: "min_nights", type: "number", required: true, initial: 7 },
            { name: "percent", type: "decimal", required: true },
          ]}
          columns={[
            planColumn,
            { label: f("min_nights"), render: (r) => String(r.min_nights) },
            { label: f("percent"), render: (r) => `${Number(r.percent)}%` },
          ]}
        />
      )}
      {tab === "promotions" && (
        <Resource
          path="/promotions"
          canEdit={canEdit}
          canDelete={false}
          fields={[
            { name: "code", required: true },
            {
              name: "discount_type",
              type: "select",
              options: choose(["percent", "fixed"]),
              required: true,
              initial: "percent",
            },
            { name: "value", type: "decimal", required: true },
            { ...currency, required: false, initial: "", hint: t("fixedOnly") },
            { name: "book_from", type: "date", nullable: true },
            { name: "book_to", type: "date", nullable: true },
            { name: "stay_from", type: "date", nullable: true },
            { name: "stay_to", type: "date", nullable: true },
            { name: "min_nights", type: "number", required: true, initial: 1 },
            { name: "usage_limit", type: "number", nullable: true },
            { name: "is_active", type: "checkbox", initial: true },
          ]}
          columns={[
            { label: f("code"), render: (r) => <strong>{String(r.code)}</strong> },
            {
              label: f("value"),
              render: (r) =>
                r.discount_type === "percent"
                  ? `${Number(r.value)}%`
                  : money(String(r.value), String(r.currency)),
            },
            {
              label: f("used_count"),
              render: (r) => `${r.used_count}${r.usage_limit ? ` / ${r.usage_limit}` : ""}`,
            },
            { label: f("is_active"), render: (r) => common(r.is_active ? "yes" : "no") },
          ]}
        />
      )}
      {tab === "cancellation" && (
        <Resource
          path="/cancellation-policies"
          canEdit={canEdit}
          fields={[
            { name: "name", type: "i18n", required: true },
            { name: "no_show_percent", type: "decimal", required: true, initial: "100" },
            { name: "tiers", type: "tiers" },
          ]}
          columns={[
            { label: f("name"), render: (r) => text(r.name) },
            {
              label: f("tiers"),
              render: (r) =>
                (r.tiers as { days_before: number; penalty_type: string; value: string }[])
                  .map((x) => `<${x.days_before}: ${Number(x.value)} ${option(x.penalty_type)}`)
                  .join(" · ") || t("free"),
            },
            { label: f("no_show_percent"), render: (r) => `${Number(r.no_show_percent)}%` },
          ]}
        />
      )}
      {tab === "deposits" && (
        <Resource
          path="/deposit-policies"
          canEdit={canEdit}
          fields={[
            { name: "name", type: "i18n", required: true },
            {
              name: "type",
              type: "select",
              options: choose(["percent", "nights", "fixed"]),
              required: true,
              initial: "percent",
            },
            { name: "value", type: "decimal", required: true },
            { name: "due_days_before", type: "number", nullable: true, hint: t("onBooking") },
          ]}
          columns={[
            { label: f("name"), render: (r) => text(r.name) },
            { label: f("value"), render: (r) => `${Number(r.value)} ${option(String(r.type))}` },
          ]}
        />
      )}
      {tab === "services" && (
        <Resource
          path="/services"
          canEdit={can("services.manage")}
          canDelete={false}
          fields={[
            { name: "code", required: true },
            { name: "name", type: "i18n", required: true },
            { name: "kind", type: "select", options: choose(SERVICE_KINDS), required: true },
            { name: "price", type: "decimal", required: true },
            currency,
            { name: "price_basis", type: "select", options: choose(BASES), required: true },
            { name: "tax_category", type: "select", options: taxCategories, required: true },
            { name: "bookable_online", type: "checkbox" },
            { name: "is_active", type: "checkbox", initial: true },
          ]}
          columns={[
            { label: f("name"), render: (r) => text(r.name) },
            { label: f("price"), render: (r) => money(String(r.price), String(r.currency)) },
            { label: f("price_basis"), render: (r) => option(String(r.price_basis)) },
            { label: f("is_active"), render: (r) => common(r.is_active ? "yes" : "no") },
          ]}
        />
      )}
    </>
  );
}
