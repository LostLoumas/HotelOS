"use client";

import { useTranslations } from "next-intl";
import { useParams } from "next/navigation";
import { Button, Notice } from "@/components/ui";
import { Link } from "@/i18n/navigation";
import { request, type Schemas } from "@/lib/api/client";
import { useDisplay } from "@/lib/format";
import { useSession } from "@/lib/session";
import { useLoad } from "@/lib/use-load";

/** A printable summary of the bill. Deliberately labelled: it is not a fiscal invoice. */
export default function Statement() {
  const { id } = useParams<{ id: string }>();
  const t = useTranslations("money");
  const f = useTranslations("f");
  const common = useTranslations("common");
  const methods = useTranslations("payments");
  const { text, money, day, option } = useDisplay();
  const { me } = useSession();
  const { data, error } = useLoad(async () => {
    const reservation = await request<Schemas["Reservation"]>("GET", `/reservations/${id}`);
    const folio = await request<Schemas["Folio"]>("GET", `/folios/${reservation.folio_id}`);
    return { reservation, folio };
  }, id);

  if (!data)
    return error ? <Notice tone="error">{error}</Notice> : <p>{common("loading")}</p>;
  const { reservation, folio } = data;
  const amount = (value: string) => money(value, folio.currency);
  const received = folio.payments.filter((p) =>
    ["paid", "partially_refunded", "refunded"].includes(p.status ?? ""),
  );

  return (
    <article className="flex max-w-2xl flex-col gap-5">
      <div className="flex gap-3 print:hidden">
        <Link href={`/dashboard/reservations/${id}`} className="self-center text-sm underline">
          {common("back")}
        </Link>
        <Button onClick={() => window.print()}>{t("print")}</Button>
      </div>
      <header>
        <p className="font-display text-2xl">{me.hotel?.name}</p>
        <h1 className="text-3xl">{t("statement")}</h1>
        <p className="font-semibold text-danger">{t("notFiscal")}</p>
        <p className="text-sm">
          {reservation.reference} · {reservation.guest.full_name}
        </p>
      </header>
      <table className="w-full text-sm [&_td]:border-b [&_td]:border-line [&_td]:py-2">
        <tbody>
          {folio.charges
            .filter((c) => !c.reversed && !c.reverses)
            .map((charge) => (
              <tr key={charge.id}>
                <td>{day(charge.service_date)}</td>
                <td>
                  {Object.keys(charge.description as object).length
                    ? text(charge.description)
                    : option(charge.type)}
                </td>
                <td className="text-right tabular-nums">{amount(charge.gross)}</td>
              </tr>
            ))}
          {received.map((payment) => (
            <tr key={payment.id}>
              <td>{day(payment.paid_at?.slice(0, 10))}</td>
              <td>
                {f("paid")} · {methods(payment.method as "cash")}
              </td>
              <td className="text-right tabular-nums">−{amount(payment.amount)}</td>
            </tr>
          ))}
          {received
            .flatMap((p) => p.refunds)
            .filter((r) => r.status === "succeeded")
            .map((refund) => (
              <tr key={refund.id}>
                <td>{day(refund.created_at.slice(0, 10))}</td>
                <td>{t("refundEntry")}</td>
                <td className="text-right tabular-nums">{amount(refund.amount)}</td>
              </tr>
            ))}
        </tbody>
      </table>
      <p className="flex justify-between text-lg font-semibold">
        <span>{t("balance")}</span>
        <span className="tabular-nums">{amount(folio.balance)}</span>
      </p>
    </article>
  );
}
