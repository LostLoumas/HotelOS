"use client";

import { useFormatter, useTranslations } from "next-intl";
import { useParams } from "next/navigation";
import { useState } from "react";
import { Bill } from "@/components/bill";
import { GuestRegister } from "@/components/guest-register";
import { PriceLines, type Price } from "@/components/price-lines";
import { RecordForm, type Row } from "@/components/resource";
import { StayActions } from "@/components/stay-actions";
import {
  Button,
  Card,
  Checkbox,
  ConfirmButton,
  Input,
  inputClass,
  Notice,
  PageTitle,
  Textarea,
} from "@/components/ui";
import { Link } from "@/i18n/navigation";
import { request, type Schemas } from "@/lib/api/client";
import { useMessages } from "@/lib/forms";
import { today, useDisplay } from "@/lib/format";
import { useSession } from "@/lib/session";
import { useLoad } from "@/lib/use-load";

const OPEN = ["pending", "awaiting_payment", "confirmed"];

export default function ReservationPage() {
  const { id } = useParams<{ id: string }>();
  const t = useTranslations("reservation");
  const f = useTranslations("f");
  const common = useTranslations("common");
  const errors = useTranslations("errors");
  const r = useTranslations("resource");
  const format = useFormatter();
  const { text, money, day, option } = useDisplay();
  const { errorText } = useMessages();
  const { can } = useSession();
  const [failure, setFailure] = useState<string>();
  const [changing, setChanging] = useState<string>();
  const [registering, setRegistering] = useState<string>();
  const [reason, setReason] = useState("");
  const [waive, setWaive] = useState(false);
  const [note, setNote] = useState("");
  const { data, error, reload } = useLoad(async () => {
    const reservation = await request<Schemas["Reservation"]>("GET", `/reservations/${id}`);
    const rooms = can("rooms.view") ? await request<Row[]>("GET", "/rooms") : [];
    return { reservation, rooms };
  }, id);

  if (!can("reservations.view"))
    return <Notice tone="error">{errors("permission_denied")}</Notice>;
  if (!data)
    return error ? (
      <Notice tone="error">{error}</Notice>
    ) : (
      <p className="text-sm text-muted">{common("loading")}</p>
    );

  const { reservation, rooms } = data;
  const status = reservation.status ?? "pending";
  const currency = reservation.currency ?? "EUR";
  const { version } = reservation;
  const stamp = (iso: string) =>
    format.dateTime(new Date(iso), { dateStyle: "medium", timeStyle: "short" });

  async function act(action: () => Promise<unknown>) {
    setFailure(undefined);
    try {
      await action();
    } catch (caught) {
      setFailure(errorText(caught));
    }
    await reload();
  }

  return (
    <>
      <Link href="/dashboard/reservations" className="text-sm underline">
        {common("back")}
      </Link>
      <PageTitle>{reservation.reference}</PageTitle>
      <div className="flex flex-col gap-5">
        {(failure || error) && <Notice tone="error">{failure ?? error}</Notice>}

        <Card>
          <dl className="grid gap-3 text-sm sm:grid-cols-3">
            {[
              [f("status"), option(status)],
              [f("source"), option(reservation.source ?? "other")],
              [f("total"), money(reservation.total, currency)],
              [f("full_name"), reservation.guest.full_name],
              [f("email"), reservation.guest.email || "—"],
              [f("phone"), reservation.guest.phone || "—"],
              ...(reservation.payment_method
                ? [[f("payment_method"), option(reservation.payment_method)]]
                : []),
              ...(reservation.payment_due_at
                ? [[f("payment_due_at"), stamp(reservation.payment_due_at)]]
                : []),
              ...(reservation.special_requests
                ? [[f("special_requests"), reservation.special_requests]]
                : []),
            ].map(([label, value]) => (
              <div key={label}>
                <dt className="text-muted">{label}</dt>
                <dd className="font-medium">{value}</dd>
              </div>
            ))}
          </dl>
          {can("reservations.modify") && ["pending", "awaiting_payment"].includes(status) && (
            <Button
              className="mt-4"
              onClick={() =>
                void act(() => request("POST", `/reservations/${id}/confirm`, { version }))
              }
            >
              {t("confirm")}
            </Button>
          )}
        </Card>

        {reservation.rooms.map((line) => {
          const open = OPEN.includes(line.status ?? "");
          return (
            <Card key={line.id} title={text(line.category_name)}>
              <p className="mb-3 text-sm">
                {day(line.check_in)} – {day(line.check_out)} ·{" "}
                {t("guests", {
                  adults: line.adults,
                  children: line.children_ages?.length ?? 0,
                })}{" "}
                · {option(line.status ?? "")}
              </p>
              {line.room_number && (
                <p className="mb-3 text-sm">
                  {f("room")} <strong>{line.room_number}</strong>{" "}
                  <span className="text-muted">({t(line.pinned ? "pinned" : "provisional")})</span>
                </p>
              )}
              <div className="mb-3">
                <StayActions
                  line={line.id}
                  status={line.status ?? ""}
                  arrived={line.check_in <= today()}
                  checkOut={line.check_out}
                  onDone={reload}
                />
              </div>
              <div className="mb-4 flex flex-wrap gap-3">
                {open && can("frontdesk.operate") && rooms.length > 0 && (
                  <select
                    aria-label={t("assign")}
                    className={`${inputClass} max-w-56`}
                    value=""
                    onChange={(event) =>
                      void act(() =>
                        request("POST", `/reservation-rooms/${line.id}/assign`, {
                          room: event.target.value,
                        }),
                      )
                    }
                  >
                    <option value="">{t("assign")}</option>
                    {rooms
                      .filter((room) => can("reservations.override") || room.category === line.category)
                      .map((room) => (
                        <option key={room.id} value={room.id}>
                          {String(room.number)}
                        </option>
                      ))}
                  </select>
                )}
                {open && can("reservations.modify") && changing !== line.id && (
                  <Button variant="secondary" onClick={() => setChanging(line.id)}>
                    {t("change")}
                  </Button>
                )}
              </div>
              {changing === line.id && (
                <div className="mb-4">
                  <p className="mb-3 text-sm text-muted">{t("changeHint")}</p>
                  <RecordForm
                    fields={[
                      { name: "check_in", type: "date", required: true },
                      { name: "check_out", type: "date", required: true },
                      { name: "adults", type: "number", required: true },
                    ]}
                    row={line as unknown as Row}
                    submitLabel={common("save")}
                    onCancel={() => setChanging(undefined)}
                    onSubmit={async (body) => {
                      await request("PATCH", `/reservation-rooms/${line.id}`, { ...body, version });
                      setChanging(undefined);
                      await reload();
                    }}
                  />
                </div>
              )}
              <PriceLines price={line.price as unknown as Price} />
              {can("guests.view") &&
                ["confirmed", "checked_in", "checked_out"].includes(line.status ?? "") && (
                  <div className="mt-4 border-t border-line pt-3">
                    <Button
                      variant="secondary"
                      aria-expanded={registering === line.id}
                      onClick={() =>
                        setRegistering(registering === line.id ? undefined : line.id)
                      }
                    >
                      {t("register")}
                    </Button>
                    {registering === line.id && (
                      <div className="mt-3">
                        <GuestRegister line={line.id} open={line.status !== "checked_out"} />
                      </div>
                    )}
                  </div>
                )}
            </Card>
          );
        })}

        {can("payments.view") && reservation.folio_id && (
          <Bill
            // Reload the bill when the booking itself changes.
            key={`${reservation.folio_id}-${version}`}
            folioId={reservation.folio_id}
            outstanding={reservation.outstanding}
            onChange={reload}
          />
        )}

        {can("reservations.cancel") && OPEN.includes(status) && (
          <Card title={t("cancelTitle")}>
            <p className="mb-3 text-sm">
              {t("penalty", { amount: money(reservation.cancellation_penalty, currency) })}
            </p>
            <div className="flex flex-col items-start gap-3">
              <div className="w-full max-w-md">
                <Input label={t("reason")} value={reason} onChange={(e) => setReason(e.target.value)} />
              </div>
              {can("reservations.override") && (
                <Checkbox label={t("waive")} checked={waive} onChange={(e) => setWaive(e.target.checked)} />
              )}
              <ConfirmButton
                label={t("cancel")}
                confirm={r("confirm")}
                onConfirm={() =>
                  void act(() =>
                    request("POST", `/reservations/${id}/cancel`, {
                      reason,
                      waive_penalty: waive,
                      version,
                    }),
                  )
                }
              />
            </div>
          </Card>
        )}

        <Card title={t("notes")}>
          <ul className="mb-4 flex flex-col gap-2 text-sm">
            {reservation.notes.map((item) => (
              <li key={item.id}>
                {item.body}
                <span className="block text-xs text-muted">
                  {item.author_name} · {stamp(item.created_at)}
                </span>
              </li>
            ))}
          </ul>
          {can("reservations.modify") && (
            <form
              className="flex flex-col items-start gap-3"
              onSubmit={(event) => {
                event.preventDefault();
                void act(async () => {
                  await request("POST", `/reservations/${id}/notes`, { body: note });
                  setNote("");
                });
              }}
            >
              <div className="w-full">
                <Textarea label={t("addNote")} required value={note} onChange={(e) => setNote(e.target.value)} />
              </div>
              <Button type="submit" variant="secondary">
                {t("addNote")}
              </Button>
            </form>
          )}
        </Card>

        <Card title={t("history")}>
          <ul className="flex flex-col gap-1 text-sm">
            {reservation.history.map((item, index) => (
              <li key={index}>
                {option(item.to_status ?? "")}
                {item.reason && ` · ${item.reason}`}
                <span className="text-muted"> · {stamp(item.created_at!)}</span>
              </li>
            ))}
          </ul>
        </Card>
      </div>
    </>
  );
}
