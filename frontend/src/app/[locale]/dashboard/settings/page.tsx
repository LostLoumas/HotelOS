"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { useTranslations } from "next-intl";
import { useEffect, useState } from "react";
import { useForm } from "react-hook-form";
import { z } from "zod";
import { Button, Card, Input, Notice, PageTitle, Select } from "@/components/ui";
import { routing } from "@/i18n/routing";
import { api, unwrap, type Schemas } from "@/lib/api/client";
import { applyServerErrors, useMessages } from "@/lib/forms";
import { useSession } from "@/lib/session";

type Hotel = Schemas["Hotel"];
type Settings = Schemas["HotelSettings"];

const profileSchema = z.object({
  name: z.string().trim().min(1, "required"),
  legal_name: z.string(),
  nif: z.string(),
  email: z.union([z.literal(""), z.email("email")]),
  phone: z.string(),
  municipality: z.string(),
  address: z.object({ line1: z.string(), postal_code: z.string(), city: z.string() }),
  default_currency: z.enum(["EUR", "AOA"]),
  timezone: z.string().min(1, "required"),
});

const operationsSchema = z.object({
  check_in_time: z.string().min(1, "required"),
  check_out_time: z.string().min(1, "required"),
  hold_minutes: z.number("holdRange").int("holdRange").min(1, "holdRange").max(1440, "holdRange"),
  prices_include_tax: z.boolean(),
  retention_days_documents: z.string().regex(/^[0-9]{0,5}$/, "invalid"),
  enabled_locales: z.array(z.enum(routing.locales)).min(1, "required"),
});

function useSave() {
  const { errorText } = useMessages();
  const common = useTranslations("common");
  const [result, setResult] = useState<{ tone: "ok" | "error"; text: string }>();
  return {
    result,
    async save(action: () => Promise<void>, onError: (error: unknown) => void) {
      setResult(undefined);
      try {
        await action();
        setResult({ tone: "ok", text: common("saved") });
      } catch (error) {
        onError(error);
        setResult({ tone: "error", text: errorText(error) });
      }
    },
  };
}

function ProfileForm({ hotel, editable }: { hotel: Hotel; editable: boolean }) {
  const t = useTranslations("hotel");
  const common = useTranslations("common");
  const { reload } = useSession();
  const { fieldText } = useMessages();
  const { result, save } = useSave();
  const {
    register,
    handleSubmit,
    setError,
    formState: { errors, isSubmitting },
  } = useForm({
    resolver: zodResolver(profileSchema),
    defaultValues: {
      name: hotel.name ?? "",
      legal_name: hotel.legal_name ?? "",
      nif: hotel.nif ?? "",
      email: hotel.email ?? "",
      phone: hotel.phone ?? "",
      municipality: hotel.municipality ?? "",
      address: {
        line1: hotel.address?.line1 ?? "",
        postal_code: hotel.address?.postal_code ?? "",
        city: hotel.address?.city ?? "",
      },
      default_currency: hotel.default_currency ?? "EUR",
      timezone: hotel.timezone ?? "",
    },
  });

  const submit = handleSubmit((values) =>
    save(
      async () => {
        await unwrap(api.PATCH("/api/v1/hotel", { body: values }));
        await reload();
      },
      (error) => applyServerErrors(error, setError),
    ),
  );

  return (
    <Card title={t("profile")}>
      <form onSubmit={submit} noValidate>
        <fieldset disabled={!editable} className="grid gap-4 sm:grid-cols-2">
          <Input label={t("name")} error={fieldText(errors.name?.message)} {...register("name")} />
          <Input label={t("legalName")} {...register("legal_name")} />
          <Input label={t("nif")} error={fieldText(errors.nif?.message)} {...register("nif")} />
          <Input label={t("email")} type="email" error={fieldText(errors.email?.message)} {...register("email")} />
          <Input label={t("phone")} type="tel" {...register("phone")} />
          <Input label={t("address")} {...register("address.line1")} />
          <Input label={t("postalCode")} {...register("address.postal_code")} />
          <Input label={t("city")} {...register("address.city")} />
          <Input label={t("municipality")} {...register("municipality")} />
          <Select label={t("currency")} hint={t("currencyWarning")} {...register("default_currency")}>
            <option value="EUR">EUR</option>
            <option value="AOA">AOA</option>
          </Select>
          <Input label={t("timezone")} error={fieldText(errors.timezone?.message)} {...register("timezone")} />
        </fieldset>
        {editable && (
          <div className="mt-5 flex flex-col items-start gap-3">
            {result && <Notice tone={result.tone}>{result.text}</Notice>}
            <Button type="submit" disabled={isSubmitting}>
              {isSubmitting ? common("saving") : common("save")}
            </Button>
          </div>
        )}
      </form>
    </Card>
  );
}

function OperationsForm({ settings, editable }: { settings: Settings; editable: boolean }) {
  const t = useTranslations("hotel");
  const locales = useTranslations("locales");
  const common = useTranslations("common");
  const { fieldText } = useMessages();
  const { result, save } = useSave();
  const {
    register,
    handleSubmit,
    setError,
    formState: { errors, isSubmitting },
  } = useForm({
    resolver: zodResolver(operationsSchema),
    defaultValues: {
      check_in_time: settings.check_in_time?.slice(0, 5) ?? "",
      check_out_time: settings.check_out_time?.slice(0, 5) ?? "",
      hold_minutes: settings.hold_minutes ?? 15,
      prices_include_tax: settings.prices_include_tax ?? true,
      retention_days_documents: String(settings.retention_days_documents ?? ""),
      enabled_locales: settings.enabled_locales ?? [],
    },
  });

  const submit = handleSubmit(({ retention_days_documents: days, ...values }) =>
    save(
      async () => {
        const body = { ...values, retention_days_documents: days ? Number(days) : null };
        await unwrap(api.PATCH("/api/v1/hotel/settings", { body }));
      },
      (error) => applyServerErrors(error, setError),
    ),
  );

  return (
    <Card title={t("operations")}>
      <form onSubmit={submit} noValidate>
        <fieldset disabled={!editable} className="grid gap-4 sm:grid-cols-3">
          <Input label={t("checkIn")} type="time" {...register("check_in_time")} />
          <Input label={t("checkOut")} type="time" {...register("check_out_time")} />
          <Input
            label={t("holdMinutes")}
            type="number"
            min={1}
            max={1440}
            error={fieldText(errors.hold_minutes?.message)}
            {...register("hold_minutes", { valueAsNumber: true })}
          />
          <div className="sm:col-span-3">
            <Input
              label={t("retentionDocuments")}
              hint={t("retentionHint")}
              inputMode="numeric"
              error={fieldText(errors.retention_days_documents?.message)}
              {...register("retention_days_documents")}
            />
          </div>
          <label className="flex items-center gap-2 text-sm sm:col-span-3">
            <input type="checkbox" {...register("prices_include_tax")} />
            {t("pricesIncludeTax")}
          </label>
          <fieldset className="flex flex-wrap gap-4 sm:col-span-3">
            <legend className="mb-1.5 text-sm font-medium">{t("locales")}</legend>
            {routing.locales.map((locale) => (
              <label key={locale} className="flex items-center gap-2 text-sm">
                <input type="checkbox" value={locale} {...register("enabled_locales")} />
                {locales(locale)}
              </label>
            ))}
            {errors.enabled_locales && (
              <p role="alert" className="w-full text-xs text-danger">
                {fieldText(errors.enabled_locales.message)}
              </p>
            )}
          </fieldset>
        </fieldset>
        {editable && (
          <div className="mt-5 flex flex-col items-start gap-3">
            {result && <Notice tone={result.tone}>{result.text}</Notice>}
            <Button type="submit" disabled={isSubmitting}>
              {isSubmitting ? common("saving") : common("save")}
            </Button>
          </div>
        )}
      </form>
    </Card>
  );
}

export default function SettingsPage() {
  const t = useTranslations("hotel");
  const nav = useTranslations("nav");
  const overview = useTranslations("overview");
  const common = useTranslations("common");
  const { me, can } = useSession();
  const { errorText } = useMessages();
  const [data, setData] = useState<{ hotel: Hotel; settings: Settings }>();
  const [error, setError] = useState<string>();
  const configured = Boolean(me.hotel?.configured);

  useEffect(() => {
    if (!configured) return;
    Promise.all([
      unwrap(api.GET("/api/v1/hotel")),
      unwrap(api.GET("/api/v1/hotel/settings")),
    ]).then(
      ([hotel, settings]) => setData({ hotel, settings }),
      (caught) => setError(errorText(caught)),
    );
  }, [configured, errorText]);

  const editable = can("hotel.configure");

  return (
    <>
      <PageTitle>{nav("settings")}</PageTitle>
      {!configured ? (
        <Notice>{overview(can("hotel.setup") ? "setupText" : "waiting")}</Notice>
      ) : error ? (
        <Notice tone="error">{error}</Notice>
      ) : !data ? (
        <p className="text-sm text-muted">{common("loading")}</p>
      ) : (
        <div className="flex flex-col gap-5">
          {!editable && <Notice>{t("readOnly")}</Notice>}
          <ProfileForm hotel={data.hotel} editable={editable} />
          <OperationsForm settings={data.settings} editable={editable} />
        </div>
      )}
    </>
  );
}
