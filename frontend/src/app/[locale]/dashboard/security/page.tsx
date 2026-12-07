"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { useFormatter, useTranslations } from "next-intl";
import Image from "next/image";
import QRCode from "qrcode";
import { useCallback, useEffect, useState } from "react";
import { useForm } from "react-hook-form";
import { z } from "zod";
import { Button, Card, Input, Notice, PageTitle } from "@/components/ui";
import { api, unwrap, type Schemas } from "@/lib/api/client";
import { useMessages } from "@/lib/forms";
import { useSession } from "@/lib/session";

const schema = z.object({ code: z.string().regex(/^\d{6}$/, "otp") });

function TwoFactor() {
  const t = useTranslations("security");
  const { me, reload } = useSession();
  const { errorText, fieldText } = useMessages();
  const [enrolment, setEnrolment] = useState<{ secret: string; qr: string }>();
  const [error, setError] = useState<string>();
  const {
    register,
    handleSubmit,
    formState: { errors, isSubmitting },
  } = useForm({ resolver: zodResolver(schema), defaultValues: { code: "" } });

  async function start() {
    setError(undefined);
    try {
      const data = await unwrap(api.POST("/api/v1/auth/2fa/setup"));
      // Rendered in the browser: the secret is never sent to a QR service.
      const qr = await QRCode.toDataURL(data.otpauth_uri, { margin: 1, width: 200 });
      setEnrolment({ secret: data.secret, qr });
    } catch (caught) {
      setError(errorText(caught));
    }
  }

  const verify = handleSubmit(async (values) => {
    setError(undefined);
    try {
      await unwrap(api.POST("/api/v1/auth/2fa/verify", { body: values }));
      await reload();
    } catch (caught) {
      setError(errorText(caught));
    }
  });

  return (
    <Card title={t("twoFactor")}>
      <div className="flex flex-col items-start gap-4">
        {error && <Notice tone="error">{error}</Notice>}
        {me.two_factor_enabled ? (
          <Notice tone="ok">{t("enabled")}</Notice>
        ) : !enrolment ? (
          <>
            <Notice>{t(me.must_set_up_2fa ? "required" : "optional")}</Notice>
            <Button onClick={start}>{t("start")}</Button>
          </>
        ) : (
          <>
            <p className="text-sm">{t("scan")}</p>
            <Image src={enrolment.qr} alt={t("qrAlt")} width={200} height={200} unoptimized />
            <p className="text-sm">
              {t("key")}: <code className="break-all">{enrolment.secret}</code>
            </p>
            <form onSubmit={verify} noValidate className="flex flex-col items-start gap-3">
              <Input
                label={t("code")}
                inputMode="numeric"
                autoComplete="one-time-code"
                error={fieldText(errors.code?.message)}
                {...register("code")}
              />
              <Button type="submit" disabled={isSubmitting}>
                {t("verify")}
              </Button>
            </form>
          </>
        )}
      </div>
    </Card>
  );
}

function Sessions() {
  const t = useTranslations("security");
  const format = useFormatter();
  const { errorText } = useMessages();
  const { me } = useSession();
  const [sessions, setSessions] = useState<Schemas["Session"][]>([]);
  const [error, setError] = useState<string>();

  const load = useCallback(
    () =>
      unwrap(api.GET("/api/v1/auth/sessions")).then(
        (page) => setSessions(page.results),
        (caught) => setError(errorText(caught)),
      ),
    [errorText],
  );

  // Enabling two-factor ends the other sessions, so reload when it changes.
  useEffect(() => {
    void load();
  }, [load, me.two_factor_enabled]);

  async function end(id: string) {
    try {
      await unwrap(api.DELETE("/api/v1/auth/sessions/{id}", { params: { path: { id } } }));
    } catch (caught) {
      setError(errorText(caught));
    }
    await load();
  }

  return (
    <Card title={t("sessions")}>
      {error && <Notice tone="error">{error}</Notice>}
      <ul className="divide-y divide-line text-sm">
        {sessions.map((session) => (
          <li key={session.id} className="flex items-center justify-between gap-4 py-3">
            <div className="min-w-0">
              <p className="truncate">{session.user_agent || session.ip}</p>
              <p className="text-muted">
                {t("since", {
                  date: format.dateTime(new Date(session.created_at), {
                    dateStyle: "medium",
                    timeStyle: "short",
                  }),
                })}
              </p>
            </div>
            {session.current ? (
              <span className="shrink-0 text-muted">{t("thisSession")}</span>
            ) : (
              <Button variant="secondary" onClick={() => end(session.id)}>
                {t("end")}
              </Button>
            )}
          </li>
        ))}
      </ul>
    </Card>
  );
}

export default function SecurityPage() {
  const t = useTranslations("security");
  return (
    <>
      <PageTitle>{t("title")}</PageTitle>
      <div className="flex flex-col gap-5">
        <TwoFactor />
        <Sessions />
      </div>
    </>
  );
}
