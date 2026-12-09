"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { useTranslations } from "next-intl";
import { useState, useSyncExternalStore } from "react";
import { useForm } from "react-hook-form";
import { z } from "zod";
import { Button, Input, Notice, PageTitle } from "@/components/ui";
import { Link } from "@/i18n/navigation";
import { api, unwrap } from "@/lib/api/client";
import { applyServerErrors, useMessages } from "@/lib/forms";

const schema = z
  .object({ password: z.string().min(12, "password_too_short"), confirm: z.string() })
  .refine((value) => value.password === value.confirm, {
    path: ["confirm"],
    message: "password_mismatch",
  });

function useHash() {
  return useSyncExternalStore(
    (notify) => {
      window.addEventListener("hashchange", notify);
      return () => window.removeEventListener("hashchange", notify);
    },
    () => window.location.hash.slice(1),
    () => null,
  );
}

export default function ResetPasswordPage() {
  const t = useTranslations("reset");
  const back = useTranslations("forgot");
  const { errorText, fieldText } = useMessages();
  const hash = useHash();
  const params = new URLSearchParams(hash ?? "");
  const uid = params.get("uid");
  const token = params.get("token");
  const [done, setDone] = useState(false);
  const [error, setError] = useState<string>();
  const {
    register,
    handleSubmit,
    setError: setFieldError,
    formState: { errors, isSubmitting },
  } = useForm({ resolver: zodResolver(schema), defaultValues: { password: "", confirm: "" } });

  const submit = handleSubmit(async ({ password }) => {
    setError(undefined);
    try {
      await unwrap(
        api.POST("/api/v1/auth/password/reset", {
          body: { uid: uid!, token: token!, password },
        }),
      );
      setDone(true);
    } catch (caught) {
      applyServerErrors(caught, setFieldError);
      setError(errorText(caught));
    }
  });

  if (hash === null) return null;

  return (
    <>
      <PageTitle>{t("title")}</PageTitle>
      <div className="flex flex-col gap-4">
        {done ? (
          <Notice tone="ok">{t("done")}</Notice>
        ) : !uid || !token ? (
          <Notice tone="error">{t("missing")}</Notice>
        ) : (
          <form onSubmit={submit} noValidate className="flex flex-col gap-4">
            {error && <Notice tone="error">{error}</Notice>}
            <Input
              label={t("password")}
              type="password"
              autoComplete="new-password"
              hint={t("hint")}
              error={fieldText(errors.password?.message)}
              {...register("password")}
            />
            <Input
              label={t("confirm")}
              type="password"
              autoComplete="new-password"
              error={fieldText(errors.confirm?.message)}
              {...register("confirm")}
            />
            <Button type="submit" disabled={isSubmitting}>
              {t("submit")}
            </Button>
          </form>
        )}
        <Link href="/login" className="text-sm text-bronze underline">
          {back("backToLogin")}
        </Link>
      </div>
    </>
  );
}
