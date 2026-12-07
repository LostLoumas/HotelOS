"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { useTranslations } from "next-intl";
import { useEffect, useState } from "react";
import { useForm } from "react-hook-form";
import { z } from "zod";
import { Button, Card, Input, Notice, PageTitle } from "@/components/ui";
import { useRouter } from "@/i18n/navigation";
import { api, unwrap, type Schemas } from "@/lib/api/client";
import { applyServerErrors, useMessages } from "@/lib/forms";
import { useSession } from "@/lib/session";

const COUNTRIES = ["PT", "AO"] as const;
type Country = (typeof COUNTRIES)[number];

const schema = z.object({
  name: z.string().trim().min(1, "required"),
  legal_name: z.string(),
  nif: z.string(),
  email: z.union([z.literal(""), z.email("email")]),
  phone: z.string(),
  municipality: z.string(),
});

export default function SetupPage() {
  const t = useTranslations("setup");
  const hotel = useTranslations("hotel");
  const countries = useTranslations("countries");
  const payments = useTranslations("payments");
  const common = useTranslations("common");
  const errorsT = useTranslations("errors");
  const router = useRouter();
  const { me, reload, can } = useSession();
  const { errorText, fieldText } = useMessages();
  const [country, setCountry] = useState<Country>();
  const [profile, setProfile] = useState<Schemas["CountryProfile"]>();
  const [error, setError] = useState<string>();
  const {
    register,
    handleSubmit,
    setError: setFieldError,
    formState: { errors, isSubmitting },
  } = useForm({
    resolver: zodResolver(schema),
    defaultValues: { name: "", legal_name: "", nif: "", email: "", phone: "", municipality: "" },
  });

  useEffect(() => {
    if (!country) return;
    let current = true;
    unwrap(api.GET("/api/v1/countries/{code}/profile", { params: { path: { code: country } } })).then(
      (data) => current && setProfile(data),
      (caught) => current && setError(errorText(caught)),
    );
    return () => {
      current = false;
    };
  }, [country, errorText]);

  const submit = handleSubmit(async (values) => {
    setError(undefined);
    try {
      await unwrap(api.POST("/api/v1/setup", { body: { ...values, country_code: country! } }));
      await reload();
      router.replace("/dashboard");
    } catch (caught) {
      applyServerErrors(caught, setFieldError);
      setError(errorText(caught));
    }
  });

  if (!can("hotel.setup")) return <Notice tone="error">{errorsT("permission_denied")}</Notice>;
  if (me.hotel?.configured) return <Notice>{errorsT("already_configured")}</Notice>;

  return (
    <>
      <PageTitle>{t("title")}</PageTitle>
      <div className="flex flex-col gap-5">
        <Card title={t("country")}>
          <p className="mb-4 text-sm text-muted">{t("countryHint")}</p>
          <div className="grid gap-3 sm:grid-cols-2">
            {COUNTRIES.map((code) => (
              <button
                key={code}
                type="button"
                aria-pressed={country === code}
                onClick={() => {
                  setProfile(undefined);
                  setCountry(code);
                }}
                className="rounded-lg border border-line p-4 text-left font-display text-xl aria-pressed:border-bronze aria-pressed:bg-bronze-soft"
              >
                {countries(code)}
              </button>
            ))}
          </div>
          {profile && (
            <dl className="mt-4 grid gap-3 text-sm sm:grid-cols-2">
              <div>
                <dt className="text-muted">{hotel("currency")}</dt>
                <dd>{profile.default_currency}</dd>
              </div>
              <div>
                <dt className="text-muted">{hotel("timezone")}</dt>
                <dd>{profile.default_timezone}</dd>
              </div>
              <div>
                <dt className="text-muted">{t("authority")}</dt>
                <dd>{profile.tax_authority}</dd>
              </div>
              <div>
                <dt className="text-muted">{t("payments")}</dt>
                <dd>{profile.payment_methods.map((method) => payments(method)).join(", ")}</dd>
              </div>
            </dl>
          )}
        </Card>
        {country && (
          <Card title={t("details")}>
            <form onSubmit={submit} noValidate className="grid gap-4 sm:grid-cols-2">
              <Input label={hotel("name")} error={fieldText(errors.name?.message)} {...register("name")} />
              <Input label={hotel("legalName")} {...register("legal_name")} />
              <Input label={hotel("nif")} error={fieldText(errors.nif?.message)} {...register("nif")} />
              <Input label={hotel("municipality")} {...register("municipality")} />
              <Input label={hotel("email")} type="email" error={fieldText(errors.email?.message)} {...register("email")} />
              <Input label={hotel("phone")} type="tel" {...register("phone")} />
              {error && (
                <div className="sm:col-span-2">
                  <Notice tone="error">{error}</Notice>
                </div>
              )}
              <div className="sm:col-span-2">
                <Button type="submit" disabled={isSubmitting}>
                  {isSubmitting ? common("saving") : t("submit")}
                </Button>
              </div>
            </form>
          </Card>
        )}
      </div>
    </>
  );
}
