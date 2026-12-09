"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { useTranslations } from "next-intl";
import { useState } from "react";
import { useForm } from "react-hook-form";
import { z } from "zod";
import { Button, Input, Notice, PageTitle } from "@/components/ui";
import { Link } from "@/i18n/navigation";
import { api, unwrap } from "@/lib/api/client";
import { useMessages } from "@/lib/forms";

const schema = z.object({ email: z.email("email") });

export default function ForgotPasswordPage() {
  const t = useTranslations("forgot");
  const login = useTranslations("login");
  const { errorText, fieldText } = useMessages();
  const [sent, setSent] = useState(false);
  const [error, setError] = useState<string>();
  const {
    register,
    handleSubmit,
    formState: { errors, isSubmitting },
  } = useForm({ resolver: zodResolver(schema), defaultValues: { email: "" } });

  const submit = handleSubmit(async (values) => {
    setError(undefined);
    try {
      await unwrap(api.POST("/api/v1/auth/password/forgot", { body: values }));
      setSent(true);
    } catch (caught) {
      setError(errorText(caught));
    }
  });

  return (
    <>
      <PageTitle>{t("title")}</PageTitle>
      <div className="flex flex-col gap-4">
        {sent ? (
          <Notice tone="ok">{t("sent")}</Notice>
        ) : (
          <form onSubmit={submit} noValidate className="flex flex-col gap-4">
            <p className="text-sm text-muted">{t("intro")}</p>
            {error && <Notice tone="error">{error}</Notice>}
            <Input
              label={login("email")}
              type="email"
              autoComplete="username"
              error={fieldText(errors.email?.message)}
              {...register("email")}
            />
            <Button type="submit" disabled={isSubmitting}>
              {t("submit")}
            </Button>
          </form>
        )}
        <Link href="/login" className="text-sm text-bronze underline">
          {t("backToLogin")}
        </Link>
      </div>
    </>
  );
}
