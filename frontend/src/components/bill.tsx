"use client";

import { useTranslations } from "next-intl";
import { useRef, useState } from "react";
import { RecordForm, type Field } from "@/components/resource";
import { Button, Card, ConfirmButton, Notice, Table } from "@/components/ui";
import { Link } from "@/i18n/navigation";
import { request, type Schemas } from "@/lib/api/client";
import { useMessages } from "@/lib/forms";
import { useDisplay } from "@/lib/format";
import { randomKey } from "@/lib/random";
import { useSession } from "@/lib/session";
import { useLoad } from "@/lib/use-load";

type Folio = Schemas["Folio"];
type Payment = Schemas["Payment"];
type Document = Schemas["Document"];

const small = "min-h-8 px-3 text-xs";

/** One open form at a time, with a key that stays the same if it is submitted twice. */
function useForm() {
  const [open, setOpen] = useState("");
  const key = useRef("");
  return {
    open,
    key,
    show: (name: string) => {
      key.current = randomKey();
      setOpen(name);
    },
    close: () => setOpen(""),
  };
}

export function Bill({
  folioId,
  outstanding,
  onChange,
}: {
  folioId: string;
  outstanding: string;
  onChange: () => Promise<unknown>;
}) {
  const t = useTranslations("money");
  const f = useTranslations("f");
  const common = useTranslations("common");
  const methods = useTranslations("payments");
  const { text, money, day, option } = useDisplay();
  const { errorText } = useMessages();
  const { can } = useSession();
  const form = useForm();
  const [failure, setFailure] = useState<string>();
  const { data, error, reload } = useLoad(async () => {
    const folio = await request<Folio>("GET", `/folios/${folioId}`);
    const documents = can("invoices.view")
      ? (await request<{ results: Document[] }>("GET", `/fiscal-documents?folio=${folioId}`)).results
      : [];
    const services =
      can("charges.post") && can("services.view")
        ? await request<Schemas["Service"][]>("GET", "/services")
        : [];
    return { folio, documents, services };
  }, folioId);

  if (!data)
    return error ? <Notice tone="error">{error}</Notice> : <p>{common("loading")}</p>;
  const { folio, documents, services } = data;
  const amount = (value: string) => money(value, folio.currency);

  async function done() {
    form.close();
    await reload();
    await onChange();
  }

  async function act(action: () => Promise<unknown>) {
    setFailure(undefined);
    try {
      await action();
    } catch (caught) {
      setFailure(errorText(caught));
    }
    await done();
  }

  const submit = (path: string, extra: Record<string, unknown> = {}) => {
    return async (body: Record<string, unknown>) => {
      await request("POST", path, { ...body, ...extra }, { "Idempotency-Key": form.key.current });
      await done();
    };
  };

  const formFor = (name: string, fields: Field[], path: string, label: string, hint?: string) =>
    form.open === name && (
      <div className="mt-3 rounded-lg border border-line bg-paper p-4">
        {hint && <p className="mb-3 text-sm text-muted">{hint}</p>}
        <RecordForm
          fields={fields}
          submitLabel={label}
          onSubmit={submit(path)}
          onCancel={form.close}
        />
      </div>
    );

  return (
    <>
      <Card title={t("bill")}>
        {(failure || error) && <Notice tone="error">{failure ?? error}</Notice>}
        <dl className="mb-4 grid gap-3 text-sm sm:grid-cols-5">
          {[
            [t("charged"), amount(folio.charged)],
            [t("paid"), amount(folio.paid)],
            [t("refunded"), amount(folio.refunded)],
            [t("outstanding"), amount(outstanding)],
            [f("status"), option(folio.payment_status)],
          ].map(([label, value]) => (
            <div key={label}>
              <dt className="text-muted">{label}</dt>
              <dd className="font-medium tabular-nums">{value}</dd>
            </div>
          ))}
        </dl>
        {folio.charges.length > 0 && (
          <Table head={[f("date"), f("description"), f("quantity"), f("gross"), ""]}>
            {folio.charges.map((charge) => (
              <tr key={charge.id} className={charge.reversed || charge.reverses ? "text-muted" : ""}>
                <td>{day(charge.service_date)}</td>
                <td>
                  {Object.keys(charge.description as object).length
                    ? text(charge.description)
                    : option(charge.type)}
                  {charge.reverses && ` (${t("reversed")})`}
                </td>
                <td>{charge.quantity}</td>
                <td className="tabular-nums">{amount(charge.gross)}</td>
                <td>
                  {can("charges.reverse") && !charge.reversed && !charge.reverses && (
                    <Button
                      variant="secondary"
                      className={small}
                      onClick={() => form.show(`reverse-${charge.id}`)}
                    >
                      {t("reverse")}
                    </Button>
                  )}
                </td>
              </tr>
            ))}
          </Table>
        )}
        {folio.charges.map(
          (charge) =>
            form.open === `reverse-${charge.id}` && (
              <div key={charge.id} className="mt-3">
                <RecordForm
                  fields={[{ name: "reason", required: true }]}
                  submitLabel={t("reverse")}
                  onSubmit={submit(`/folio-charges/${charge.id}/reverse`)}
                  onCancel={form.close}
                />
              </div>
            ),
        )}
        <div className="mt-4 flex flex-wrap gap-2">
          {can("payments.take") && Number(outstanding) > 0 && (
            <Button onClick={() => form.show("take")}>{t("take")}</Button>
          )}
          {services.length > 0 && (
            <Button variant="secondary" onClick={() => form.show("extra")}>
              {t("addExtra")}
            </Button>
          )}
          <Link
            href={`/dashboard/reservations/${folio.reservation}/statement`}
            className="self-center text-sm underline"
          >
            {t("statement")}
          </Link>
        </div>
        {formFor(
          "take",
          [
            { name: "amount", type: "decimal", required: true, initial: outstanding },
            {
              name: "method",
              type: "select",
              required: true,
              options: (["cash", "tpa", "bank_transfer"] as const).map((value) => ({
                value,
                label: methods(value),
              })),
            },
            { name: "reference" },
          ],
          `/folios/${folio.id}/payments`,
          t("take"),
          t("takeHint"),
        )}
        {formFor(
          "extra",
          [
            {
              name: "service",
              type: "select",
              required: true,
              options: services
                .filter((s) => s.is_active && s.currency === folio.currency)
                .map((s) => ({ value: s.id, label: `${text(s.name)} · ${amount(s.price)}` })),
            },
            { name: "quantity", type: "number", required: true, initial: 1 },
          ],
          `/folios/${folio.id}/charges`,
          t("addExtra"),
        )}
      </Card>

      {folio.payments.length > 0 && (
        <Card title={t("payments")}>
          <ul className="divide-y divide-line">
            {folio.payments.map((payment) => (
              <li key={payment.id} className="py-3">
                <PaymentRow payment={payment} act={act} form={form} submit={submit} />
              </li>
            ))}
          </ul>
        </Card>
      )}

      {can("invoices.view") && (
        <Card title={t("invoices")}>
          <ul className="mb-3 divide-y divide-line">
            {documents.map((document) => (
              <li key={document.id} className="py-3 text-sm">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <p>
                    <strong>{document.provider_number || option(document.type)}</strong>{" "}
                    <span className="text-muted">
                      {document.provider_number && `${option(document.type)} · `}
                      {option(document.status)}
                      {document.error && ` · ${document.error}`}
                    </span>
                    {document.adapter === "fake" && (
                      <span className="block text-xs text-danger">{document.certification_ref}</span>
                    )}
                  </p>
                  <span className="tabular-nums">{amount(document.gross)}</span>
                </div>
                <div className="mt-2 flex flex-wrap gap-2">
                  {can("invoices.issue") && document.status === "draft" && (
                    <Button className={small} onClick={() => form.show(`record-${document.id}`)}>
                      {t("record")}
                    </Button>
                  )}
                  {can("invoices.issue") && document.status === "failed" && (
                    <Button
                      className={small}
                      onClick={() =>
                        void act(() => request("POST", `/fiscal-documents/${document.id}/retry`))
                      }
                    >
                      {t("retry")}
                    </Button>
                  )}
                  {can("invoices.issue") && ["draft", "failed"].includes(document.status) && (
                    <ConfirmButton
                      label={t("discard")}
                      confirm={t("discard")}
                      onConfirm={() =>
                        void act(() => request("POST", `/fiscal-documents/${document.id}/discard`))
                      }
                    />
                  )}
                  {can("invoices.correct") &&
                    document.status === "issued" &&
                    document.type === "invoice" &&
                    !documents.some(
                      (other) => other.corrects === document.id && other.status !== "discarded",
                    ) && (
                      <Button
                        variant="secondary"
                        className={small}
                        onClick={() => form.show(`credit-${document.id}`)}
                      >
                        {t("credit")}
                      </Button>
                    )}
                </div>
                {formFor(
                  `record-${document.id}`,
                  [
                    { name: "provider_number", required: true },
                    { name: "series" },
                    { name: "atcud" },
                    { name: "certification_ref" },
                  ],
                  `/fiscal-documents/${document.id}/record`,
                  t("record"),
                  t("recordHint"),
                )}
                {formFor(
                  `credit-${document.id}`,
                  [{ name: "reason", required: true }],
                  `/fiscal-documents/${document.id}/credit-note`,
                  t("credit"),
                  t("creditHint"),
                )}
              </li>
            ))}
          </ul>
          {can("invoices.issue") && (
            <Button variant="secondary" onClick={() => form.show("invoice")}>
              {t("issue")}
            </Button>
          )}
          {formFor(
            "invoice",
            [{ name: "name" }, { name: "nif" }, { name: "address" }, { name: "country" }],
            `/folios/${folio.id}/fiscal-documents`,
            t("issue"),
          )}
        </Card>
      )}
    </>
  );
}

function PaymentRow({
  payment,
  act,
  form,
  submit,
}: {
  payment: Payment;
  act: (action: () => Promise<unknown>) => Promise<void>;
  form: ReturnType<typeof useForm>;
  submit: (path: string) => (body: Record<string, unknown>) => Promise<void>;
}) {
  const t = useTranslations("money");
  const methods = useTranslations("payments");
  const { money, option } = useDisplay();
  const { can, me } = useSession();
  const refundable = ["paid", "partially_refunded"].includes(payment.status ?? "");
  return (
    <div className="text-sm">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p>
          <strong>{methods(payment.method as "cash")}</strong>{" "}
          <span className="text-muted">
            {option(payment.purpose ?? "full")} · {option(payment.status ?? "pending")}
            {payment.provider !== "offline" && ` · ${t("online")}`}
            {payment.reference && ` · ${payment.reference}`}
          </span>
        </p>
        <span className="tabular-nums">{money(payment.amount, payment.currency)}</span>
      </div>
      {payment.attention && (
        <div className="mt-2">
          <Notice tone="error">{option(payment.attention)}</Notice>
          {can("payments.refund") && (
            <Button
              variant="secondary"
              className={`${small} mt-2`}
              onClick={() => form.show(`resolve-${payment.id}`)}
            >
              {t("resolve")}
            </Button>
          )}
        </div>
      )}
      {payment.refunds.map((refund) => (
        <div key={refund.id} className="mt-1 flex flex-wrap items-center gap-2 text-muted">
          <span>
            {t("refundEntry")} {money(refund.amount, refund.currency)} ·{" "}
            {option(refund.status ?? "processing")} · {refund.reason}
          </span>
          {refund.status === "requested" && can("payments.refund_approve") && (
            <>
              {refund.requested_by !== me.id && (
                <ConfirmButton
                  label={t("approve")}
                  confirm={t("approve")}
                  onConfirm={() =>
                    void act(() => request("POST", `/refunds/${refund.id}/approve`, { approve: true }))
                  }
                />
              )}
              <ConfirmButton
                label={t("reject")}
                confirm={t("reject")}
                onConfirm={() =>
                  void act(() => request("POST", `/refunds/${refund.id}/approve`, { approve: false }))
                }
              />
            </>
          )}
        </div>
      ))}
      <div className="mt-2 flex flex-wrap gap-2">
        {payment.status === "pending" &&
          payment.provider === "offline" &&
          can("payments.confirm_offline") && (
            <>
              <ConfirmButton
                label={t("received")}
                confirm={t("received")}
                onConfirm={() =>
                  void act(() =>
                    request("POST", `/payments/${payment.id}/confirm-offline`, { received: true }),
                  )
                }
              />
              <ConfirmButton
                label={t("notReceived")}
                confirm={t("notReceived")}
                onConfirm={() =>
                  void act(() =>
                    request("POST", `/payments/${payment.id}/confirm-offline`, { received: false }),
                  )
                }
              />
            </>
          )}
        {refundable && can("payments.refund") && (
          <Button
            variant="secondary"
            className={small}
            onClick={() => form.show(`refund-${payment.id}`)}
          >
            {t("refund")}
          </Button>
        )}
      </div>
      {form.open === `refund-${payment.id}` && (
        <div className="mt-3 rounded-lg border border-line bg-paper p-4">
          {payment.provider === "offline" && <p className="mb-3 text-muted">{t("refundHint")}</p>}
          <RecordForm
            fields={[
              { name: "amount", type: "decimal", required: true },
              { name: "reason", required: true },
              ...(payment.provider === "offline"
                ? [{ name: "reference", required: true }]
                : []),
            ]}
            submitLabel={t("refund")}
            onSubmit={submit(`/payments/${payment.id}/refunds`)}
            onCancel={form.close}
          />
        </div>
      )}
      {form.open === `resolve-${payment.id}` && (
        <div className="mt-3">
          <RecordForm
            fields={[{ name: "note", required: true }]}
            submitLabel={t("resolve")}
            onSubmit={submit(`/payments/${payment.id}/resolve`)}
            onCancel={form.close}
          />
        </div>
      )}
    </div>
  );
}
