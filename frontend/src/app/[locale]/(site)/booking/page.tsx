"use client";

import { useLocale, useTranslations } from "next-intl";
import { useState } from "react";
import { Button, Input, Notice } from "@/components/ui";
import { request } from "@/lib/api/client";
import { useMessages } from "@/lib/forms";

export default function FindBooking() {
  const t = useTranslations("site.find");
  const locale = useLocale();
  const { errorText } = useMessages();
  const [email, setEmail] = useState("");
  const [sent, setSent] = useState(false);
  const [failure, setFailure] = useState<string>();
  const [busy, setBusy] = useState(false);

  async function submit(event: React.FormEvent) {
    event.preventDefault();
    setBusy(true);
    setFailure(undefined);
    try {
      await request("POST", "/public/booking-links", { email, locale });
      setSent(true);
    } catch (error) {
      setFailure(errorText(error));
    }
    setBusy(false);
  }

  return (
    <div className="mx-auto flex max-w-md flex-col gap-5 px-5 pt-12">
      <h1 className="text-4xl">{t("title")}</h1>
      <p>{t("text")}</p>
      {failure && <Notice tone="error">{failure}</Notice>}
      {sent ? (
        <Notice tone="ok">{t("sent")}</Notice>
      ) : (
        <form onSubmit={submit} className="flex flex-col gap-4">
          <Input
            label={t("email")}
            type="email"
            autoComplete="email"
            required
            value={email}
            onChange={(e) => setEmail(e.target.value)}
          />
          <Button type="submit" disabled={busy}>
            {t("send")}
          </Button>
        </form>
      )}
    </div>
  );
}
