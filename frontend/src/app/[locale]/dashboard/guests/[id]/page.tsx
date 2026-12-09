"use client";

import { useTranslations } from "next-intl";
import { useParams } from "next/navigation";
import { useState } from "react";
import { DataRequests } from "@/components/data-requests";
import { Documents } from "@/components/documents";
import { RecordForm, type Row } from "@/components/resource";
import { Card, Notice, PageTitle } from "@/components/ui";
import { Link } from "@/i18n/navigation";
import { request, type Schemas } from "@/lib/api/client";
import { useDisplay } from "@/lib/format";
import { useSession } from "@/lib/session";
import { useLoad } from "@/lib/use-load";

export default function GuestPage() {
  const { id } = useParams<{ id: string }>();
  const t = useTranslations("guests");
  const common = useTranslations("common");
  const errors = useTranslations("errors");
  const { day, money, option } = useDisplay();
  const { can } = useSession();
  const [saved, setSaved] = useState(false);
  const { data, error, reload } = useLoad(async () => {
    const [guest, stays] = await Promise.all([
      request<Schemas["GuestDetail"]>("GET", `/guests/${id}`),
      can("reservations.view")
        ? request<{ results: Schemas["ReservationSummary"][] }>("GET", `/reservations?guest=${id}`)
        : Promise.resolve({ results: [] }),
    ]);
    return { guest, stays: stays.results };
  }, id);

  if (!can("guests.view")) return <Notice tone="error">{errors("permission_denied")}</Notice>;
  if (!data)
    return error ? (
      <Notice tone="error">{error}</Notice>
    ) : (
      <p className="text-sm text-muted">{common("loading")}</p>
    );

  const { guest, stays } = data;
  const editable = can("guests.manage") && !guest.anonymised_at;
  return (
    <>
      <Link href="/dashboard/guests" className="text-sm underline">
        {common("back")}
      </Link>
      <PageTitle>{guest.full_name}</PageTitle>
      <div className="flex flex-col gap-5">
        {guest.anonymised_at && <Notice>{t("anonymised")}</Notice>}
        {saved && <Notice tone="ok">{common("saved")}</Notice>}
        {editable && (
          <Card title={t("details")}>
            <RecordForm
              fields={[
                { name: "full_name", required: true },
                { name: "email" },
                { name: "phone" },
                { name: "nif" },
                { name: "surname" },
                { name: "given_name" },
                { name: "nationality", hint: "PT, ES, AO…" },
                { name: "birth_date", type: "date", nullable: true },
                { name: "birth_place" },
                { name: "residence_country", hint: "PT, ES, AO…" },
                { name: "residence_place" },
              ]}
              row={guest as unknown as Row}
              submitLabel={common("save")}
              onSubmit={async (body) => {
                setSaved(false);
                await request("PATCH", `/guests/${id}`, body);
                setSaved(true);
                await reload();
              }}
            />
          </Card>
        )}
        <Card title={t("stays")}>
          {stays.length === 0 ? (
            <p className="text-sm text-muted">{t("noStays")}</p>
          ) : (
            <ul className="flex flex-col gap-2 text-sm">
              {stays.map((stay) => (
                <li key={stay.id}>
                  <Link href={`/dashboard/reservations/${stay.id}`} className="underline">
                    {stay.reference}
                  </Link>{" "}
                  · {day(stay.check_in)} – {day(stay.check_out)} · {option(stay.status ?? "")} ·{" "}
                  {money(stay.total, stay.currency ?? "EUR")}
                </li>
              ))}
            </ul>
          )}
        </Card>
        {can("guests.documents") && !guest.anonymised_at && (
          <Card title={t("documents")}>
            <Documents guest={id} />
          </Card>
        )}
        {can("privacy.manage") && (
          <Card title={t("requests")}>
            <DataRequests guest={id} onChange={reload} />
          </Card>
        )}
      </div>
    </>
  );
}
