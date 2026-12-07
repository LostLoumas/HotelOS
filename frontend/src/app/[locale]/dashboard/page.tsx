"use client";

import { useTranslations } from "next-intl";
import { useEffect, useState } from "react";
import { RevenueFigures, TodayFigures } from "@/components/overview-figures";
import { Card, PageTitle } from "@/components/ui";
import { Link } from "@/i18n/navigation";
import { api, unwrap, type Schemas } from "@/lib/api/client";
import { useSession } from "@/lib/session";

export default function OverviewPage() {
  const t = useTranslations("overview");
  const countries = useTranslations("countries");
  const { me, can } = useSession();
  const [hotel, setHotel] = useState<Schemas["Hotel"]>();
  const configured = Boolean(me.hotel?.configured);

  useEffect(() => {
    if (configured) unwrap(api.GET("/api/v1/hotel")).then(setHotel, () => undefined);
  }, [configured]);

  return (
    <>
      <PageTitle>{t("welcome", { name: me.full_name.split(" ")[0] })}</PageTitle>
      {!configured ? (
        <Card title={t("setupTitle")}>
          {can("hotel.setup") ? (
            <>
              <p className="mb-4 text-sm text-muted">{t("setupText")}</p>
              <Link
                href="/dashboard/setup"
                className="inline-flex min-h-10 items-center rounded-md bg-bronze px-4 text-sm font-medium text-surface hover:bg-bronze-dark"
              >
                {t("setupAction")}
              </Link>
            </>
          ) : (
            <p className="text-sm text-muted">{t("waiting")}</p>
          )}
        </Card>
      ) : (
        hotel && (
          <div className="flex flex-col gap-6">
            {can("analytics.operations") && (
              <>
                <TodayFigures />
                {can("analytics.financial") && <RevenueFigures />}
              </>
            )}
            <Card title={hotel.name}>
              <dl className="grid gap-4 text-sm sm:grid-cols-4">
                {[
                  [t("country"), hotel.country_code && countries(hotel.country_code)],
                  [t("currency"), hotel.default_currency],
                  [t("timezone"), hotel.timezone],
                  [t("status"), t(hotel.status === "live" ? "statusLive" : "statusSetup")],
                ].map(([label, value]) => (
                  <div key={label}>
                    <dt className="text-muted">{label}</dt>
                    <dd className="font-medium">{value}</dd>
                  </div>
                ))}
              </dl>
            </Card>
          </div>
        )
      )}
    </>
  );
}
