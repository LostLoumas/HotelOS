"use client";

import { useLocale, useTranslations } from "next-intl";
import { useCallback, useEffect, useState } from "react";
import { NightStrip } from "@/components/site/night-strip";
import { PayPanel } from "@/components/site/pay-panel";
import { Button, Notice } from "@/components/ui";
import { Link } from "@/i18n/navigation";
import { ApiError, request, type Schemas } from "@/lib/api/client";
import { pick } from "@/lib/content";
import { useMessages } from "@/lib/forms";
import { useDisplay } from "@/lib/format";

type Booking = Schemas["PublicBooking"];
type Stay = {
  category_name: unknown;
  check_in: string;
  check_out: string;
  adults: number;
  children_ages: number[];
};

/** Reached from an emailed link. The token stays in the fragment, away from server logs. */
export default function ManageBooking() {
  const t = useTranslations("site.manage");
  const common = useTranslations("common");
  const { errorText } = useMessages();
  const [token, setToken] = useState("");
  const [bookings, setBookings] = useState<Booking[]>();
  const [failure, setFailure] = useState<string>();

  const load = useCallback(
    async (value: string) => {
      try {
        setBookings(
          await request<Booking[]>("GET", "/public/bookings", undefined, {
            "X-Booking-Token": value,
          }),
        );
        setFailure(undefined);
      } catch (error) {
        setBookings(undefined);
        setFailure(errorText(error));
      }
    },
    [errorText],
  );

  useEffect(() => {
    const read = () => {
      const value = new URLSearchParams(window.location.hash.slice(1)).get("token") ?? "";
      setToken(value);
      void load(value);
    };
    read();
    window.addEventListener("hashchange", read);
    return () => window.removeEventListener("hashchange", read);
  }, [load]);

  return (
    <div className="mx-auto flex max-w-2xl flex-col gap-6 px-5 pt-12">
      <h1 className="text-4xl">{t("title")}</h1>
      {failure && <Notice tone="error">{failure}</Notice>}
      {!bookings && !failure && <p className="text-muted">{common("loading")}</p>}
      {bookings?.length === 0 && <p>{t("none")}</p>}
      {bookings?.map((booking) => (
        <BookingCard
          key={booking.reference}
          booking={booking}
          token={token}
          onChange={(next) =>
            setBookings(bookings.map((b) => (b.reference === next.reference ? next : b)))
          }
          reload={() => load(token)}
        />
      ))}
      <Link href="/booking" className="self-start underline">
        {t("ask")}
      </Link>
    </div>
  );
}

function BookingCard({
  booking,
  token,
  onChange,
  reload,
}: {
  booking: Booking;
  token: string;
  onChange: (booking: Booking) => void;
  reload: () => Promise<void>;
}) {
  const t = useTranslations("site.manage");
  const done = useTranslations("site.done");
  const pay = useTranslations("site.pay");
  const locale = useLocale();
  const { errorText } = useMessages();
  const { money, day, option } = useDisplay();
  const [asking, setAsking] = useState(false);
  const [failure, setFailure] = useState<string>();
  const [busy, setBusy] = useState(false);
  const rooms = booking.rooms as unknown as Stay[];
  const toPay = Number(booking.deposit) > 0 ? booking.deposit : booking.total;

  async function cancel() {
    setBusy(true);
    setFailure(undefined);
    try {
      onChange(
        await request<Booking>(
          "POST",
          `/public/bookings/${booking.reference}/cancel`,
          { expected_penalty: booking.cancellation_penalty },
          { "X-Booking-Token": token },
        ),
      );
      setAsking(false);
    } catch (error) {
      setFailure(errorText(error));
      if (error instanceof ApiError && error.problem.code === "price_changed") await reload();
    }
    setBusy(false);
  }

  return (
    <article className="flex flex-col gap-4 rounded-xl border border-line bg-surface p-5">
      <header className="flex flex-wrap items-baseline justify-between gap-2">
        <h2 className="text-2xl">{booking.reference}</h2>
        <span className="rounded-full bg-bronze-soft px-3 py-1 text-sm">
          {option(booking.status)}
        </span>
      </header>
      {rooms.map((room, index) => (
        <div key={index} className="flex flex-col gap-2">
          <p className="font-medium">
            {pick(room.category_name, locale)} ·{" "}
            {t("guests", { count: room.adults + room.children_ages.length })}
          </p>
          <div className="max-w-md">
            <NightStrip checkIn={room.check_in} checkOut={room.check_out} />
          </div>
        </div>
      ))}
      {booking.status !== "cancelled" && (
        <p className="flex justify-between border-t border-line pt-3 font-semibold">
          <span>{t("total")}</span>
          <span className="tabular-nums">{money(booking.total, booking.currency)}</span>
        </p>
      )}
      {booking.bank_details && booking.payment_due_at && (
        <Notice>
          <p>
            {done("transfer", {
              amount: money(toPay, booking.currency),
              date: day(booking.payment_due_at.slice(0, 10)),
            })}
          </p>
          <p className="mt-2 font-medium whitespace-pre-line">{booking.bank_details}</p>
        </Notice>
      )}
      {Number(booking.paid) > 0 && (
        <p className="text-sm">
          {pay("paid", {
            amount: money(Number(booking.paid) - Number(booking.refunded), booking.currency),
          })}
        </p>
      )}
      {Number(booking.due_now) > 0 && booking.pay_methods.length > 0 && (
        <PayPanel
          reference={booking.reference}
          token={token}
          amount={booking.due_now}
          currency={booking.currency}
          methods={booking.pay_methods}
        />
      )}
      {booking.status === "cancelled" && <Notice>{t("cancelled")}</Notice>}
      {failure && <Notice tone="error">{failure}</Notice>}
      {booking.cancellable &&
        (asking ? (
          <div className="flex flex-col gap-3">
            <p>
              {Number(booking.cancellation_penalty) > 0
                ? t("penalty", { amount: money(booking.cancellation_penalty, booking.currency) })
                : t("free")}
            </p>
            <div className="flex flex-wrap gap-2">
              <Button variant="danger" disabled={busy} onClick={cancel}>
                {t("confirm")}
              </Button>
              <Button variant="secondary" onClick={() => setAsking(false)}>
                {t("keep")}
              </Button>
            </div>
          </div>
        ) : (
          <Button variant="secondary" className="self-start" onClick={() => setAsking(true)}>
            {t("cancel")}
          </Button>
        ))}
    </article>
  );
}
