"use client";

import { useFormatter, useTranslations } from "next-intl";
import { useState } from "react";
import { RecordForm, type Row } from "@/components/resource";
import {
  Button,
  Card,
  Checkbox,
  ConfirmButton,
  Notice,
  PageTitle,
  Table,
  Tabs,
  inputClass,
} from "@/components/ui";
import { Link } from "@/i18n/navigation";
import { request, type Schemas } from "@/lib/api/client";
import { useMessages } from "@/lib/forms";
import { useDisplay } from "@/lib/format";
import { useSession } from "@/lib/session";
import { useLoad } from "@/lib/use-load";

type Page<T> = { results: T[]; next: string | null };

export default function PaymentsPage() {
  const t = useTranslations("money.page");
  const errors = useTranslations("errors");
  const { can } = useSession();
  const tabs = [
    ...(can("payments.view") ? ["transactions"] : []),
    ...(can("payments.refund_approve") ? ["approvals"] : []),
    ...(can("payments.reconcile") ? ["reconcile"] : []),
    ...(can("payments.configure") || can("finance.view") || can("invoices.configure")
      ? ["settings"]
      : []),
  ] as ("transactions" | "approvals" | "reconcile" | "settings")[];
  const [tab, setTab] = useState(tabs[0]);

  if (!tab) return <Notice tone="error">{errors("permission_denied")}</Notice>;
  return (
    <>
      <PageTitle>{t("title")}</PageTitle>
      <Tabs
        tabs={tabs.map((key) => ({ key, label: t(key) }))}
        value={tab}
        onChange={setTab}
      />
      {tab === "transactions" && <Transactions />}
      {tab === "approvals" && <Approvals />}
      {tab === "reconcile" && <Reconcile />}
      {tab === "settings" && <Settings />}
    </>
  );
}

function Transactions() {
  const t = useTranslations("money.page");
  const f = useTranslations("f");
  const resource = useTranslations("resource");
  const methods = useTranslations("payments");
  const format = useFormatter();
  const { money, option } = useDisplay();
  const [attention, setAttention] = useState(false);
  const [size, setSize] = useState(50);
  const query = `page_size=${size}${attention ? "&attention=true" : ""}`;
  const { data, error } = useLoad(
    () => request<Page<Schemas["Payment"]>>("GET", `/payments?${query}`),
    query,
  );

  return (
    <div className="flex flex-col gap-3">
      <Checkbox
        label={t("attention")}
        checked={attention}
        onChange={(e) => setAttention(e.target.checked)}
      />
      {error && <Notice tone="error">{error}</Notice>}
      {data?.results.length === 0 && <p className="text-muted">{resource("empty")}</p>}
      {data && data.results.length > 0 && (
        <Table head={[f("date"), f("booking"), f("method"), f("amount"), f("status")]}>
          {data.results.map((payment) => (
            <tr key={payment.id}>
              <td>{format.dateTime(new Date(payment.created_at), { dateStyle: "medium" })}</td>
              <td>
                <Link href={`/dashboard/reservations/${payment.reservation}`} className="underline">
                  {payment.reservation_reference}
                </Link>
              </td>
              <td>{methods(payment.method as "cash")}</td>
              <td className="tabular-nums">{money(payment.amount, payment.currency)}</td>
              <td>
                {option(payment.status ?? "")}
                {payment.attention && (
                  <span className="block text-xs text-danger">{option(payment.attention)}</span>
                )}
              </td>
            </tr>
          ))}
        </Table>
      )}
      {data?.next && size < 200 && (
        <Button variant="secondary" className="self-start" onClick={() => setSize(size + 50)}>
          {t("more")}
        </Button>
      )}
    </div>
  );
}

function Approvals() {
  const f = useTranslations("f");
  const t = useTranslations("money");
  const resource = useTranslations("resource");
  const { money } = useDisplay();
  const { errorText } = useMessages();
  const { me } = useSession();
  const [failure, setFailure] = useState<string>();
  const { data, error, reload } = useLoad(
    () => request<Page<Schemas["Refund"]>>("GET", "/refunds?status=requested&page_size=200"),
    "approvals",
  );

  async function decide(id: string, approve: boolean) {
    setFailure(undefined);
    try {
      await request("POST", `/refunds/${id}/approve`, { approve });
    } catch (caught) {
      setFailure(errorText(caught));
    }
    await reload();
  }

  return (
    <div className="flex flex-col gap-3">
      {(error || failure) && <Notice tone="error">{error ?? failure}</Notice>}
      {data?.results.length === 0 && <p className="text-muted">{resource("empty")}</p>}
      {data && data.results.length > 0 && (
        <Table head={[f("booking"), f("amount"), f("reason"), f("full_name"), ""]}>
          {data.results.map((refund) => (
            <tr key={refund.id}>
              <td>{refund.reservation_reference}</td>
              <td className="tabular-nums">{money(refund.amount, refund.currency)}</td>
              <td>{refund.reason}</td>
              <td>{refund.requested_by_name}</td>
              <td className="flex gap-2">
                {refund.requested_by !== me.id && (
                  <ConfirmButton
                    label={t("approve")}
                    confirm={t("approve")}
                    onConfirm={() => void decide(refund.id, true)}
                  />
                )}
                <ConfirmButton
                  label={t("reject")}
                  confirm={t("reject")}
                  onConfirm={() => void decide(refund.id, false)}
                />
              </td>
            </tr>
          ))}
        </Table>
      )}
    </div>
  );
}

function Reconcile() {
  const t = useTranslations("money.page");
  const f = useTranslations("f");
  const common = useTranslations("common");
  const methods = useTranslations("payments");
  const { money, option } = useDisplay();
  const { errorText } = useMessages();
  const { me } = useSession();
  const [open, setOpen] = useState<Schemas["BatchDetail"]>();
  const [failure, setFailure] = useState<string>();
  const { data, error, reload } = useLoad(async () => {
    const batches = await request<Schemas["Batch"][]>("GET", "/reconciliations");
    const sources = await request<string[]>("GET", "/reconciliation-sources");
    return { batches, sources };
  }, "reconcile");

  async function run(action: () => Promise<Schemas["BatchDetail"]>) {
    setFailure(undefined);
    try {
      setOpen(await action());
    } catch (caught) {
      setFailure(errorText(caught));
    }
  }

  const unsettled = (open?.unsettled ?? []) as unknown as Schemas["Payment"][];
  const summary = (batch: Schemas["Batch"]) =>
    t("result", {
      matched: batch.matched,
      exceptions: batch.exceptions,
      fees: money(batch.fees, batch.currency),
    });

  return (
    <div className="flex flex-col gap-5">
      {(error || failure) && <Notice tone="error">{error ?? failure}</Notice>}
      <Card title={t("import")}>
        <p className="mb-3 text-sm text-muted">{t("csvHint")}</p>
        <RecordForm
          fields={[
            { name: "label", required: true },
            {
              name: "provider",
              type: "select",
              // The empty choice means the bank's own statement.
              options: (data?.sources ?? []).map((value) => ({ value, label: value })),
              hint: t("bank"),
            },
            {
              name: "currency",
              type: "select",
              required: true,
              initial: me.hotel?.default_currency,
              options: ["EUR", "AOA"].map((value) => ({ value, label: value })),
            },
            { name: "csv", type: "textarea", required: true },
          ]}
          submitLabel={t("import")}
          onSubmit={async (body) => {
            setOpen(await request<Schemas["BatchDetail"]>("POST", "/reconciliations", body));
            await reload();
          }}
        />
      </Card>

      {open && (
        <Card title={open.label}>
          <p className="mb-3 text-sm">{summary(open as unknown as Schemas["Batch"])}</p>
          <Table head={[f("reference"), f("amount"), f("fee"), f("booking"), f("status")]}>
            {open.lines.map((line) => (
              <tr key={line.id}>
                <td>{line.external_ref}</td>
                <td className="tabular-nums">{money(line.amount, open.currency)}</td>
                <td className="tabular-nums">{money(line.fee ?? "0", open.currency)}</td>
                <td>{line.reservation_reference ?? "—"}</td>
                <td>
                  {option(line.status ?? "")}
                  {line.status !== "matched" && unsettled.some((p) => p.amount === line.amount) && (
                    <select
                      aria-label={t("match")}
                      className={`${inputClass} mt-1`}
                      value=""
                      onChange={(event) =>
                        void run(async () => {
                          const batch = await request<Schemas["BatchDetail"]>(
                            "POST",
                            `/reconciliations/${open.id}/match`,
                            { line: line.id, payment: event.target.value },
                          );
                          await reload();
                          return batch;
                        })
                      }
                    >
                      <option value="">{t("match")}</option>
                      {unsettled
                        .filter((p) => p.amount === line.amount)
                        .map((p) => (
                          <option key={p.id} value={p.id}>
                            {p.reservation_reference} · {methods(p.method as "cash")}
                          </option>
                        ))}
                    </select>
                  )}
                </td>
              </tr>
            ))}
          </Table>
          {unsettled.length > 0 && (
            <>
              <h3 className="mt-5 mb-2 text-lg">{t("unsettled")}</h3>
              <ul className="text-sm">
                {unsettled.map((p) => (
                  <li key={p.id}>
                    {p.reservation_reference} · {methods(p.method as "cash")} ·{" "}
                    {money(p.amount, p.currency)}
                  </li>
                ))}
              </ul>
            </>
          )}
        </Card>
      )}

      {!data && !error && <p className="text-muted">{common("loading")}</p>}
      <ul className="flex flex-col gap-2">
        {data?.batches.map((batch) => (
          <li key={batch.id}>
            <button
              type="button"
              className="text-left text-sm underline"
              onClick={() => void run(() => request("GET", `/reconciliations/${batch.id}`))}
            >
              {batch.label} · {batch.currency} · {summary(batch)}
            </button>
          </li>
        ))}
      </ul>
    </div>
  );
}

function Settings() {
  const { can } = useSession();
  return (
    <div className="flex flex-col gap-5">
      {can("payments.configure") && <Providers />}
      {can("finance.view") && <ApprovalLimit />}
      {can("invoices.configure") && <Invoicing />}
    </div>
  );
}

function Providers() {
  const t = useTranslations("money.page");
  const common = useTranslations("common");
  const methods = useTranslations("payments");
  const { option } = useDisplay();
  const { me } = useSession();
  const [saved, setSaved] = useState("");
  const { data, error, reload } = useLoad(
    () => request<Schemas["Provider"][]>("GET", "/payment-providers"),
    "providers",
  );

  return (
    <Card title={t("providers")}>
      {error && <Notice tone="error">{error}</Notice>}
      {me.hotel?.country_code === "AO" && (
        <div className="mb-4">
          <Notice>{t("angolaNote")}</Notice>
        </div>
      )}
      {data?.map((provider) => (
        <section key={provider.provider} className="mb-6 flex flex-col gap-3 last:mb-0">
          <h3 className="text-lg">
            {provider.provider === "fake" ? t("testGateway") : "Stripe"}
          </h3>
          {provider.provider === "stripe" && <Notice>{t("stripeNote")}</Notice>}
          {saved === provider.provider && <Notice tone="ok">{common("saved")}</Notice>}
          {provider.webhook_path && provider.provider !== "fake" && (
            <p className="text-sm">
              {t("webhook")}: <code className="break-all">{provider.webhook_path}</code>
            </p>
          )}
          {provider.configured_fields.length > 0 && (
            <p className="text-sm text-muted">{t("keysSaved")}</p>
          )}
          <RecordForm
            key={`${provider.provider}-${provider.is_active}`}
            row={
              {
                id: provider.provider,
                method_types: provider.method_types,
                mode: provider.mode,
                is_active: provider.is_active,
              } as unknown as Row
            }
            fields={[
              {
                name: "method_types",
                type: "multi",
                options: provider.supported_methods.map((value) => ({
                  value,
                  label: methods(value as "card"),
                })),
              },
              {
                name: "mode",
                type: "select",
                required: true,
                options: ["sandbox", "live"].map((value) => ({ value, label: option(value) })),
              },
              ...provider.credential_fields.map((name) => ({ name })),
              { name: "is_active", type: "checkbox" as const },
            ]}
            submitLabel={common("save")}
            onSubmit={async (body) => {
              const credentials = Object.fromEntries(
                provider.credential_fields
                  .filter((name) => body[name])
                  .map((name) => [name, body[name]]),
              );
              const rest = Object.fromEntries(
                Object.entries(body).filter(([k]) => !provider.credential_fields.includes(k)),
              );
              setSaved("");
              await request("PATCH", `/payment-providers/${provider.provider}`, {
                ...rest,
                credentials,
              });
              setSaved(provider.provider);
              await reload();
            }}
          />
        </section>
      ))}
    </Card>
  );
}

function ApprovalLimit() {
  const t = useTranslations("money.page");
  const common = useTranslations("common");
  const { can } = useSession();
  const [saved, setSaved] = useState(false);
  const { data, error } = useLoad(
    () => request<Schemas["PaymentSettings"]>("GET", "/payment-settings"),
    "limit",
  );
  if (!data) return error ? <Notice tone="error">{error}</Notice> : null;
  const limits = data.refund_approval_above as Record<string, string>;
  return (
    <Card title={t("approval")}>
      <p className="mb-3 text-sm text-muted">{t("approvalHint")}</p>
      {saved && <Notice tone="ok">{common("saved")}</Notice>}
      {can("finance.configure") && (
        <RecordForm
          row={{ id: "limit", limit_EUR: limits.EUR, limit_AOA: limits.AOA } as unknown as Row}
          fields={[
            { name: "limit_EUR", type: "text" },
            { name: "limit_AOA", type: "text" },
          ]}
          submitLabel={common("save")}
          onSubmit={async (body) => {
            setSaved(false);
            await request("PATCH", "/payment-settings", {
              refund_approval_above: {
                EUR: String(body.limit_EUR ?? ""),
                AOA: String(body.limit_AOA ?? ""),
              },
            });
            setSaved(true);
          }}
        />
      )}
    </Card>
  );
}

function Invoicing() {
  const t = useTranslations("money.page");
  const common = useTranslations("common");
  const { option } = useDisplay();
  const [saved, setSaved] = useState(false);
  const { data, error } = useLoad(
    () => request<Schemas["FiscalProvider"]>("GET", "/fiscal/provider"),
    "fiscal",
  );
  if (!data && !error) return null;
  return (
    <Card title={t("invoicing")}>
      {error && <Notice tone="error">{error}</Notice>}
      {saved && <Notice tone="ok">{common("saved")}</Notice>}
      {data && (
        <RecordForm
          row={{ id: "fiscal", ...data } as unknown as Row}
          fields={[
            {
              name: "adapter",
              type: "select",
              required: true,
              options: data.options.map((value) => ({ value, label: option(value) })),
            },
            { name: "software_name" },
          ]}
          submitLabel={common("save")}
          onSubmit={async (body) => {
            setSaved(false);
            await request("PATCH", "/fiscal/provider", body);
            setSaved(true);
          }}
        />
      )}
    </Card>
  );
}
