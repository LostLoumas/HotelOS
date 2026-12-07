"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { useFormatter, useLocale, useTranslations } from "next-intl";
import { useCallback, useEffect, useState } from "react";
import { useForm } from "react-hook-form";
import { z } from "zod";
import { Button, Card, Input, inputClass, Notice, PageTitle, Select } from "@/components/ui";
import { routing, type Locale } from "@/i18n/routing";
import { api, unwrap, type Schemas } from "@/lib/api/client";
import { applyServerErrors, useMessages } from "@/lib/forms";
import { useSession } from "@/lib/session";

type Staff = Schemas["Staff"];
type Role = Schemas["Role"];

const schema = z.object({
  full_name: z.string().trim().min(1, "required"),
  email: z.email("email"),
  role: z.string().min(1, "required"),
  preferred_locale: z.enum(routing.locales),
});

function useRoleName() {
  const t = useTranslations("roles");
  const locale = useLocale();
  return (role: { code: string; name: Record<string, string> }) =>
    t.has(role.code) ? t(role.code) : (role.name[locale] ?? Object.values(role.name)[0]);
}

/** A destructive action that asks for a second click. */
function ConfirmButton({ label, onConfirm }: { label: string; onConfirm: () => void }) {
  const t = useTranslations("users");
  const [armed, setArmed] = useState(false);
  return (
    <Button
      variant={armed ? "danger" : "secondary"}
      className="min-h-8 px-3 text-xs"
      onBlur={() => setArmed(false)}
      onClick={() => {
        if (armed) onConfirm();
        setArmed(!armed);
      }}
    >
      {armed ? `${t("confirm")}: ${label}` : label}
    </Button>
  );
}

function InviteForm({ roles, onInvited }: { roles: Role[]; onInvited: () => void }) {
  const t = useTranslations("users");
  const locales = useTranslations("locales");
  const locale = useLocale() as Locale;
  const roleName = useRoleName();
  const { errorText, fieldText } = useMessages();
  const [result, setResult] = useState<{ tone: "ok" | "error"; text: string }>();
  const {
    register,
    handleSubmit,
    reset,
    setError,
    formState: { errors, isSubmitting },
  } = useForm({
    resolver: zodResolver(schema),
    defaultValues: { full_name: "", email: "", role: "", preferred_locale: locale },
  });

  const submit = handleSubmit(async (values) => {
    setResult(undefined);
    try {
      await unwrap(api.POST("/api/v1/users", { body: values }));
      reset();
      setResult({ tone: "ok", text: t("invited") });
      onInvited();
    } catch (error) {
      applyServerErrors(error, setError);
      setResult({ tone: "error", text: errorText(error) });
    }
  });

  return (
    <Card title={t("invite")}>
      <form onSubmit={submit} noValidate className="grid gap-4 sm:grid-cols-2">
        <Input label={t("fullName")} error={fieldText(errors.full_name?.message)} {...register("full_name")} />
        <Input label={t("email")} type="email" error={fieldText(errors.email?.message)} {...register("email")} />
        <Select label={t("role")} error={fieldText(errors.role?.message)} {...register("role")}>
          <option value="">—</option>
          {roles.map((role) => (
            <option key={role.id} value={role.id}>
              {roleName(role)}
            </option>
          ))}
        </Select>
        <Select label={t("locale")} {...register("preferred_locale")}>
          {routing.locales.map((code) => (
            <option key={code} value={code}>
              {locales(code)}
            </option>
          ))}
        </Select>
        <div className="flex flex-col items-start gap-3 sm:col-span-2">
          {result && <Notice tone={result.tone}>{result.text}</Notice>}
          <Button type="submit" disabled={isSubmitting}>
            {t("send")}
          </Button>
        </div>
      </form>
    </Card>
  );
}

export default function UsersPage() {
  const t = useTranslations("users");
  const common = useTranslations("common");
  const errorsT = useTranslations("errors");
  const format = useFormatter();
  const roleName = useRoleName();
  const { me, can } = useSession();
  const { errorText } = useMessages();
  const [staff, setStaff] = useState<Staff[]>();
  const [roles, setRoles] = useState<Role[]>([]);
  const [error, setError] = useState<string>();
  const allowed = can("accounts.manage");

  const load = useCallback(async () => {
    try {
      const [page, allRoles] = await Promise.all([
        unwrap(api.GET("/api/v1/users", { params: { query: { page_size: 200 } } })),
        unwrap(api.GET("/api/v1/roles")),
      ]);
      setStaff(page.results);
      setRoles(allRoles);
    } catch (caught) {
      setError(errorText(caught));
    }
  }, [errorText]);

  useEffect(() => {
    // State is set only after the requests resolve.
    // eslint-disable-next-line react-hooks/set-state-in-effect
    if (allowed) void load();
  }, [allowed, load]);

  if (!allowed) return <Notice tone="error">{errorsT("permission_denied")}</Notice>;

  // Only roles whose permissions you also hold can be granted (the server enforces this).
  const grantable = roles.filter((role) =>
    role.permissions.every((code) => me.permissions.includes(code)),
  );

  async function act(action: () => Promise<unknown>) {
    setError(undefined);
    try {
      await action();
    } catch (caught) {
      setError(errorText(caught));
    }
    await load();
  }

  return (
    <>
      <PageTitle>{t("title")}</PageTitle>
      <div className="flex flex-col gap-5">
        {error && <Notice tone="error">{error}</Notice>}
        {!staff ? (
          <p className="text-sm text-muted">{common("loading")}</p>
        ) : (
          <div className="overflow-x-auto rounded-xl border border-line bg-surface">
            <table className="w-full text-left text-sm">
              <thead className="border-b border-line text-muted">
                <tr>
                  {[t("fullName"), t("role"), t("status"), t("twoFactor"), t("lastLogin"), t("actions")].map(
                    (heading) => (
                      <th key={heading} scope="col" className="px-4 py-3 font-medium">
                        {heading}
                      </th>
                    ),
                  )}
                </tr>
              </thead>
              <tbody>
                {staff.map((person) => {
                  const self = person.email === me.email;
                  const manageable =
                    !self && grantable.some((role) => role.id === person.role.id);
                  const path = { params: { path: { id: person.id } } };
                  return (
                    <tr key={person.id} className="border-b border-line last:border-0">
                      <td className="px-4 py-3">
                        <span className="font-medium">{person.full_name}</span>{" "}
                        {self && <span className="text-muted">{t("you")}</span>}
                        <span className="block text-muted">{person.email}</span>
                      </td>
                      <td className="px-4 py-3">
                        {manageable ? (
                          <select
                            aria-label={`${t("role")}: ${person.full_name}`}
                            className={`${inputClass} min-w-40`}
                            value={person.role.id}
                            onChange={(event) =>
                              act(() =>
                                unwrap(
                                  api.PATCH("/api/v1/users/{id}", {
                                    ...path,
                                    body: { role: event.target.value },
                                  }),
                                ),
                              )
                            }
                          >
                            {grantable.map((role) => (
                              <option key={role.id} value={role.id}>
                                {roleName(role)}
                              </option>
                            ))}
                          </select>
                        ) : (
                          roleName(person.role)
                        )}
                      </td>
                      <td className="px-4 py-3">{t(person.is_active ? "active" : "inactive")}</td>
                      <td className="px-4 py-3">{common(person.two_factor_enabled ? "yes" : "no")}</td>
                      <td className="px-4 py-3 whitespace-nowrap">
                        {person.last_login
                          ? format.dateTime(new Date(person.last_login), {
                              dateStyle: "short",
                              timeStyle: "short",
                            })
                          : t("never")}
                      </td>
                      <td className="px-4 py-3">
                        {manageable && (
                          <div className="flex gap-2">
                            <ConfirmButton
                              label={t(person.is_active ? "deactivate" : "activate")}
                              onConfirm={() =>
                                act(() =>
                                  unwrap(
                                    api.PATCH("/api/v1/users/{id}", {
                                      ...path,
                                      body: { is_active: !person.is_active },
                                    }),
                                  ),
                                )
                              }
                            />
                            {person.two_factor_enabled && (
                              <ConfirmButton
                                label={t("reset2fa")}
                                onConfirm={() =>
                                  act(() =>
                                    unwrap(api.POST("/api/v1/users/{id}/reset-2fa", path)),
                                  )
                                }
                              />
                            )}
                          </div>
                        )}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
        <InviteForm roles={grantable} onInvited={load} />
      </div>
    </>
  );
}
