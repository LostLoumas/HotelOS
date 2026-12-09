"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { useTranslations } from "next-intl";
import { useState } from "react";
import { useForm } from "react-hook-form";
import { z } from "zod";
import { Button, Input, Notice, PageTitle } from "@/components/ui";
import { Link, useRouter } from "@/i18n/navigation";
import { api, ApiError, unwrap } from "@/lib/api/client";
import { useMessages } from "@/lib/forms";

const schema = z.object({
  email: z.email("email"),
  password: z.string().min(1, "required"),
  otp: z.string(),
});

export default function LoginPage() {
  const t = useTranslations("login");
  const router = useRouter();
  const { errorText, fieldText } = useMessages();
  const [needsOtp, setNeedsOtp] = useState(false);
  const [error, setError] = useState<string>();
  const {
    register,
    handleSubmit,
    formState: { errors, isSubmitting },
  } = useForm({
    resolver: zodResolver(schema),
    defaultValues: { email: "", password: "", otp: "" },
  });

  const submit = handleSubmit(async (values) => {
    setError(undefined);
    try {
      await unwrap(api.POST("/api/v1/auth/login", { body: values }));
      router.replace("/dashboard");
    } catch (caught) {
      if (caught instanceof ApiError && caught.problem.code === "otp_required") setNeedsOtp(true);
      else setError(errorText(caught));
    }
  });

  return (
    <>
      <PageTitle>{t("title")}</PageTitle>
      <form onSubmit={submit} noValidate className="flex flex-col gap-4">
        {error && <Notice tone="error">{error}</Notice>}
        <Input
          label={t("email")}
          type="email"
          autoComplete="username"
          error={fieldText(errors.email?.message)}
          {...register("email")}
        />
        <Input
          label={t("password")}
          type="password"
          autoComplete="current-password"
          error={fieldText(errors.password?.message)}
          {...register("password")}
        />
        {needsOtp && (
          <Input
            label={t("otp")}
            hint={t("otpHint")}
            inputMode="numeric"
            autoComplete="one-time-code"
            autoFocus
            {...register("otp")}
          />
        )}
        <Button type="submit" disabled={isSubmitting}>
          {t("submit")}
        </Button>
        <Link href="/forgot-password" className="text-sm text-bronze underline">
          {t("forgot")}
        </Link>
      </form>
    </>
  );
}
