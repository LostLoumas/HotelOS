"use client";

import { useTranslations } from "next-intl";
import { useCallback, useEffect, useState } from "react";
import { PAY_STORE } from "@/components/site/pay-panel";
import { Button, Notice } from "@/components/ui";
import { Link } from "@/i18n/navigation";
import { request, type Schemas } from "@/lib/api/client";
import { useMessages } from "@/lib/forms";
import { useDisplay } from "@/lib/format";

const WAITING = ["pending", "processing"];
const POLL_MS = 4000;
const POLLS = 30;

type Context = { id: string; token: string; simulate: boolean; cancelled: boolean };

/** Where a payment provider sends the guest back. The server, not the URL, says how it went. */
export default function PaymentReturn() {
  const t = useTranslations("site.pay");
  const common = useTranslations("common");
  const { money } = useDisplay();
  const { errorText } = useMessages();
  const [context, setContext] = useState<Context>();
  const [payment, setPayment] = useState<Schemas["PublicPayment"]>();
  const [failure, setFailure] = useState<string>();
  const [round, setRound] = useState(0);

  useEffect(() => {
    const query = new URLSearchParams(window.location.search);
    // Read after the first render: the server cannot see the tab's storage.
    // eslint-disable-next-line react-hooks/set-state-in-effect
    setContext({
      id: query.get("payment") ?? "",
      token: sessionStorage.getItem(PAY_STORE) ?? "",
      simulate: query.get("simulate") === "1",
      cancelled: query.get("cancelled") === "1",
    });
  }, []);

  const load = useCallback(async () => {
    if (!context?.token || !context.id) return;
    try {
      setPayment(
        await request<Schemas["PublicPayment"]>(
          "GET",
          `/public/payments/${encodeURIComponent(context.id)}/status`,
          undefined,
          { "X-Booking-Token": context.token },
        ),
      );
      setFailure(undefined);
    } catch (error) {
      setFailure(errorText(error));
    }
  }, [context, errorText]);

  useEffect(() => {
    // State is set only after the request resolves.
    // eslint-disable-next-line react-hooks/set-state-in-effect
    void load();
  }, [load, round]);

  const waiting = payment && WAITING.includes(payment.status);
  useEffect(() => {
    if (!waiting || round >= POLLS) return;
    const timer = setTimeout(() => setRound((n) => n + 1), POLL_MS);
    return () => clearTimeout(timer);
  }, [waiting, round, payment]);

  async function simulate(outcome: string) {
    try {
      await request("POST", `/public/fake-payments/${encodeURIComponent(context!.id)}`, { outcome });
      // A moment for the signed callback to be processed.
      setTimeout(() => setRound((n) => n + 1), 800);
    } catch (error) {
      setFailure(errorText(error));
    }
  }

  const test = context?.simulate && (payment?.instructions as { test?: boolean })?.test;

  return (
    <div className="mx-auto flex max-w-md flex-col items-start gap-5 px-5 pt-12">
      <h1 className="text-4xl">{t("title")}</h1>
      {failure && <Notice tone="error">{failure}</Notice>}
      {context && !context.token && <p>{t("noLink")}</p>}
      {context?.token && !payment && !failure && <p className="text-muted">{common("loading")}</p>}
      {payment && (
        <>
          <p className="text-2xl tabular-nums">{money(payment.amount, payment.currency)}</p>
          {payment.status === "paid" && <Notice tone="ok">{t("success")}</Notice>}
          {["failed", "expired"].includes(payment.status) && (
            <Notice tone="error">{t("failed")}</Notice>
          )}
          {waiting && (
            <Notice>
              {context!.cancelled
                ? t("cancelled")
                : payment.method === "multibanco"
                  ? t("voucher")
                  : payment.method === "mb_way" || payment.method === "multicaixa_express"
                    ? t("phone")
                    : t("waiting")}
            </Notice>
          )}
          {test && waiting && (
            <fieldset className="flex flex-col items-start gap-2 rounded-lg border border-dashed border-line p-4">
              <legend className="px-1 text-sm text-muted">{t("test")}</legend>
              <Button onClick={() => void simulate("paid")}>{t("testPaid")}</Button>
              <Button variant="secondary" onClick={() => void simulate("failed")}>
                {t("testFailed")}
              </Button>
              <Button variant="secondary" onClick={() => void simulate("processing")}>
                {t("testProcessing")}
              </Button>
            </fieldset>
          )}
        </>
      )}
      {context?.token && (
        <Link href={`/booking/manage#token=${context.token}`} className="underline">
          {t("back")}
        </Link>
      )}
    </div>
  );
}
