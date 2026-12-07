"use client";

import { useLocale, useTranslations } from "next-intl";
import { useRef, useState } from "react";
import { Button, Notice } from "@/components/ui";
import { request, type Schemas } from "@/lib/api/client";
import { useMessages } from "@/lib/forms";
import { useDisplay } from "@/lib/format";
import { randomKey } from "@/lib/random";

export const PAY_STORE = "hotelos.pay";

/** Sends the guest to pay what is due now. The amount comes from the server. */
export function PayPanel({
  reference,
  token,
  amount,
  currency,
  methods,
}: {
  reference: string;
  token: string;
  amount: string;
  currency: string;
  methods: string[];
}) {
  const t = useTranslations("site.pay");
  const names = useTranslations("payments");
  const locale = useLocale();
  const { money } = useDisplay();
  const { errorText } = useMessages();
  const [busy, setBusy] = useState(false);
  const [failure, setFailure] = useState<string>();
  const keys = useRef<Record<string, string>>({});

  async function pay(method: string) {
    setBusy(true);
    setFailure(undefined);
    try {
      // Kept in this tab, so the return page can ask how it went without a token in any URL.
      sessionStorage.setItem(PAY_STORE, token);
      const payment = await request<Schemas["PublicPayment"]>(
        "POST",
        `/public/bookings/${reference}/payments`,
        { method, locale },
        { "X-Booking-Token": token, "Idempotency-Key": (keys.current[method] ??= randomKey()) },
      );
      const url = (payment.instructions as { url?: string }).url;
      if (url) window.location.assign(url);
      return;
    } catch (error) {
      delete keys.current[method];
      setFailure(errorText(error));
    }
    setBusy(false);
  }

  return (
    <div className="flex flex-col items-start gap-3">
      <p className="text-lg font-semibold">{t("now", { amount: money(amount, currency) })}</p>
      {failure && <Notice tone="error">{failure}</Notice>}
      <div className="flex flex-wrap gap-2">
        {methods.map((method) => (
          <Button
            key={method}
            className="min-h-12"
            disabled={busy}
            onClick={() => void pay(method)}
          >
            {t("with", { method: names(method as "card") })}
          </Button>
        ))}
      </div>
    </div>
  );
}
