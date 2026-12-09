"use client";

import { useTranslations } from "next-intl";
import { useState } from "react";
import { StayActions } from "@/components/stay-actions";
import { Button, Card, Input, Notice, PageTitle, Table } from "@/components/ui";
import { Link } from "@/i18n/navigation";
import { download, request, type Schemas } from "@/lib/api/client";
import { useMessages } from "@/lib/forms";
import { today, useDisplay } from "@/lib/format";
import { useSession } from "@/lib/session";
import { useLoad } from "@/lib/use-load";

type Stay = Schemas["DeskStay"];

export default function FrontDeskPage() {
  const t = useTranslations("desk");
  const common = useTranslations("common");
  const errors = useTranslations("errors");
  const { day } = useDisplay();
  const { can } = useSession();
  const { data, error, reload } = useLoad(() =>
    request<Schemas["Today"]>("GET", "/frontdesk/today"),
  );

  if (!can("frontdesk.operate")) return <Notice tone="error">{errors("permission_denied")}</Notice>;
  return (
    <>
      <PageTitle>{t("title")}</PageTitle>
      {error && <Notice tone="error">{error}</Notice>}
      {!data ? (
        !error && <p className="text-sm text-muted">{common("loading")}</p>
      ) : (
        <div className="flex flex-col gap-6">
          <p className="text-sm text-muted">{day(data.date)}</p>
          <Stays
            title={t("arrivals")}
            stays={data.arrivals}
            status="confirmed"
            onDone={reload}
          />
          <Stays
            title={t("departures")}
            stays={data.departures}
            status="checked_in"
            onDone={reload}
          />
          <Stays
            title={t("inHouse")}
            stays={data.in_house.filter((s) => s.check_out > data.date)}
            status="checked_in"
            onDone={reload}
          />
          {can("guests.documents") && <RegisterExport />}
        </div>
      )}
    </>
  );
}

function Stays({
  title,
  stays,
  status,
  onDone,
}: {
  title: string;
  stays: Stay[];
  status: string;
  onDone: () => Promise<void>;
}) {
  const t = useTranslations("desk");
  const f = useTranslations("f");
  const { text, money, day, option } = useDisplay();
  return (
    <section>
      <h2 className="mb-2 text-lg">
        {title} <span className="text-muted tabular-nums">{stays.length}</span>
      </h2>
      {stays.length === 0 ? (
        <p className="text-sm text-muted">{t("none")}</p>
      ) : (
        <Table head={[f("room"), f("booking"), f("dates"), t("owed"), ""]}>
          {stays.map((stay) => (
            <tr key={stay.line} className="align-top">
              <td>
                <strong>{stay.room_number ?? "—"}</strong>
                <span className="block text-muted">
                  {option(stay.housekeeping_status ?? "")}
                </span>
              </td>
              <td>
                <Link href={`/dashboard/reservations/${stay.reservation}`} className="underline">
                  {stay.reference}
                </Link>
                <span className="block">{stay.guest_name}</span>
                <span className="block text-muted">{text(stay.category_name)}</span>
              </td>
              <td>
                {day(stay.check_in)} – {day(stay.check_out)}
              </td>
              <td className="tabular-nums">{money(stay.balance, stay.currency)}</td>
              <td>
                <StayActions line={stay.line} status={status} arrived onDone={onDone} />
              </td>
            </tr>
          ))}
        </Table>
      )}
    </section>
  );
}

function RegisterExport() {
  const t = useTranslations("desk");
  const f = useTranslations("f");
  const { errorText } = useMessages();
  const [start, setStart] = useState(today);
  const [end, setEnd] = useState(today);
  const [failure, setFailure] = useState<string>();
  return (
    <Card title={t("register")}>
      <p className="mb-3 text-sm text-muted">{t("registerHint")}</p>
      <form
        className="flex flex-wrap items-end gap-3"
        onSubmit={(event) => {
          event.preventDefault();
          setFailure(undefined);
          download(
            "GET",
            `/guest-register?start=${start}&end=${end}`,
            `guest-register-${start}-${end}.csv`,
          ).catch((caught) => setFailure(errorText(caught)));
        }}
      >
        <Input
          label={f("start_date")}
          type="date"
          required
          value={start}
          onChange={(e) => setStart(e.target.value)}
        />
        <Input
          label={f("end_date")}
          type="date"
          required
          value={end}
          onChange={(e) => setEnd(e.target.value)}
        />
        <Button type="submit" variant="secondary">
          {t("download")}
        </Button>
      </form>
      {failure && (
        <div className="mt-3">
          <Notice tone="error">{failure}</Notice>
        </div>
      )}
    </Card>
  );
}
