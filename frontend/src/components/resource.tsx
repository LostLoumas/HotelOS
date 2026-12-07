"use client";

import { useTranslations } from "next-intl";
import { useState } from "react";
import {
  Button,
  Card,
  Checkbox,
  ConfirmButton,
  Input,
  Notice,
  Select,
  Table,
  Textarea,
} from "@/components/ui";
import { ApiError, request } from "@/lib/api/client";
import { useMessages } from "@/lib/forms";
import { useDisplay } from "@/lib/format";
import { useLoad } from "@/lib/use-load";

export type Row = Record<string, unknown> & { id: string };
export type Option = { value: string; label: string };
export type Field = {
  name: string;
  type?:
    | "text"
    | "number"
    | "decimal"
    | "date"
    | "select"
    | "checkbox"
    | "i18n"
    | "i18ntext"
    | "multi"
    | "list"
    | "textarea"
    | "tiers";
  options?: Option[];
  required?: boolean;
  /** An empty input is sent as null rather than left out. */
  nullable?: boolean;
  /** Multi-select values are numbers (weekdays, months). */
  numeric?: boolean;
  initial?: unknown;
  hint?: string;
};
export type Column = { label: string; render: (row: Row) => React.ReactNode };
type Tier = { days_before: string; penalty_type: string; value: string };

const CONTENT_LOCALES = ["pt-PT", "en"] as const;

function initialValue(field: Field, row?: Row): unknown {
  const value = row ? row[field.name] : field.initial;
  switch (field.type) {
    case "checkbox":
      return Boolean(value);
    case "i18n":
    case "i18ntext":
      return { ...((value as object) ?? {}) };
    case "multi":
      return ((value as unknown[]) ?? []).map(String);
    case "list":
      return ((value as string[]) ?? []).join(", ");
    case "tiers":
      return ((value as Tier[]) ?? []).map((tier) => ({ ...tier }));
    default:
      return value === null || value === undefined ? "" : String(value);
  }
}

export function toPayload(fields: Field[], values: Record<string, unknown>) {
  const body: Record<string, unknown> = {};
  for (const field of fields) {
    const value = values[field.name];
    if (field.type === "multi") {
      body[field.name] = (value as string[]).map((item) => (field.numeric ? Number(item) : item));
    } else if (field.type === "list") {
      body[field.name] = String(value)
        .split(",")
        .map((item) => item.trim())
        .filter(Boolean);
    } else if (value === "") {
      if (field.nullable) body[field.name] = null;
      else if (!field.type || ["text", "textarea", "select"].includes(field.type))
        body[field.name] = "";
    } else {
      body[field.name] = field.type === "number" ? Number(value) : value;
    }
  }
  return body;
}

function TierEditor({
  value,
  onChange,
}: {
  value: Tier[];
  onChange: (tiers: Tier[]) => void;
}) {
  const t = useTranslations("resource");
  const f = useTranslations("f");
  const { option } = useDisplay();
  const set = (index: number, patch: Partial<Tier>) =>
    onChange(value.map((tier, i) => (i === index ? { ...tier, ...patch } : tier)));
  return (
    <fieldset className="flex flex-col gap-3 sm:col-span-2">
      <legend className="mb-1 text-sm font-medium">{f("tiers")}</legend>
      <p className="text-xs text-muted">{t("tiersHint")}</p>
      {value.map((tier, index) => (
        <div key={index} className="grid items-end gap-3 sm:grid-cols-[1fr_1fr_1fr_auto]">
          <Input
            label={f("days_before")}
            type="number"
            min={1}
            required
            value={tier.days_before}
            onChange={(e) => set(index, { days_before: e.target.value })}
          />
          <Select
            label={f("penalty_type")}
            value={tier.penalty_type}
            onChange={(e) => set(index, { penalty_type: e.target.value })}
          >
            {["percent", "nights", "fixed"].map((code) => (
              <option key={code} value={code}>
                {option(code)}
              </option>
            ))}
          </Select>
          <Input
            label={f("value")}
            inputMode="decimal"
            required
            value={tier.value}
            onChange={(e) => set(index, { value: e.target.value })}
          />
          <Button variant="secondary" onClick={() => onChange(value.filter((_, i) => i !== index))}>
            {t("remove")}
          </Button>
        </div>
      ))}
      <Button
        variant="secondary"
        className="self-start"
        onClick={() => onChange([...value, { days_before: "7", penalty_type: "percent", value: "50" }])}
      >
        {t("addTier")}
      </Button>
    </fieldset>
  );
}

export function RecordForm({
  fields,
  row,
  submitLabel,
  onSubmit,
  onCancel,
}: {
  fields: Field[];
  row?: Row;
  submitLabel: string;
  onSubmit: (body: Record<string, unknown>) => Promise<void>;
  onCancel?: () => void;
}) {
  const f = useTranslations("f");
  const common = useTranslations("common");
  const locales = useTranslations("locales");
  const { errorText, fieldText } = useMessages();
  const blank = () =>
    Object.fromEntries(fields.map((field) => [field.name, initialValue(field, row)]));
  const [values, setValues] = useState<Record<string, unknown>>(blank);
  const [problem, setProblem] = useState<ApiError>();
  const [failure, setFailure] = useState<string>();
  const [busy, setBusy] = useState(false);
  const set = (name: string, value: unknown) => setValues((all) => ({ ...all, [name]: value }));

  async function submit(event: React.FormEvent) {
    event.preventDefault();
    setBusy(true);
    setProblem(undefined);
    setFailure(undefined);
    try {
      await onSubmit(toPayload(fields, values));
      if (!row) setValues(blank());
    } catch (error) {
      if (error instanceof ApiError) setProblem(error);
      setFailure(errorText(error));
    }
    setBusy(false);
  }

  return (
    <form onSubmit={submit} className="grid gap-4 sm:grid-cols-2">
      {fields.map((field) => {
        const label = f(field.name);
        const error = fieldText(problem?.problem.errors?.[field.name]?.[0]);
        const value = values[field.name];
        const shared = { label, error, hint: field.hint, required: field.required };
        if (field.type === "tiers")
          return (
            <TierEditor
              key={field.name}
              value={value as Tier[]}
              onChange={(next) => set(field.name, next)}
            />
          );
        if (field.type === "i18n" || field.type === "i18ntext") {
          const map = value as Record<string, string>;
          const Control = field.type === "i18n" ? Input : Textarea;
          return CONTENT_LOCALES.map((locale, index) => (
            <Control
              key={`${field.name}.${locale}`}
              label={`${label} · ${locales(locale)}`}
              error={index === 0 ? error : undefined}
              required={field.required && index === 0}
              value={map[locale] ?? ""}
              onChange={(e) => set(field.name, { ...map, [locale]: e.target.value })}
            />
          ));
        }
        if (field.type === "checkbox")
          return (
            <Checkbox
              key={field.name}
              label={label}
              checked={value as boolean}
              onChange={(e) => set(field.name, e.target.checked)}
            />
          );
        if (field.type === "multi") {
          const chosen = value as string[];
          return (
            <fieldset key={field.name} className="sm:col-span-2">
              <legend className="text-sm font-medium">{label}</legend>
              {field.hint && <p className="text-xs text-muted">{field.hint}</p>}
              <div className="flex flex-wrap gap-x-4">
                {field.options?.map((item) => (
                  <Checkbox
                    key={item.value}
                    label={item.label}
                    checked={chosen.includes(item.value)}
                    onChange={(e) =>
                      set(
                        field.name,
                        e.target.checked
                          ? [...chosen, item.value]
                          : chosen.filter((v) => v !== item.value),
                      )
                    }
                  />
                ))}
              </div>
            </fieldset>
          );
        }
        if (field.type === "select")
          return (
            <Select
              key={field.name}
              {...shared}
              value={value as string}
              onChange={(e) => set(field.name, e.target.value)}
            >
              <option value="">—</option>
              {field.options?.map((item) => (
                <option key={item.value} value={item.value}>
                  {item.label}
                </option>
              ))}
            </Select>
          );
        if (field.type === "textarea")
          return (
            <div key={field.name} className="sm:col-span-2">
              <Textarea
                {...shared}
                value={value as string}
                onChange={(e) => set(field.name, e.target.value)}
              />
            </div>
          );
        return (
          <Input
            key={field.name}
            {...shared}
            type={field.type === "number" || field.type === "date" ? field.type : "text"}
            inputMode={field.type === "decimal" ? "decimal" : undefined}
            value={value as string}
            onChange={(e) => set(field.name, e.target.value)}
          />
        );
      })}
      <div className="flex flex-col items-start gap-3 sm:col-span-2">
        {failure && <Notice tone="error">{failure}</Notice>}
        <div className="flex gap-2">
          <Button type="submit" disabled={busy}>
            {busy ? common("saving") : submitLabel}
          </Button>
          {onCancel && (
            <Button variant="secondary" onClick={onCancel}>
              {common("cancel")}
            </Button>
          )}
        </div>
      </div>
    </form>
  );
}

/** A hotel-configuration list with add, edit and delete. The server decides what is allowed. */
export function Resource({
  path,
  fields,
  columns,
  canEdit,
  canCreate = canEdit,
  canUpdate = canEdit,
  canDelete = canEdit,
  editableFields,
  deletable,
  actions,
}: {
  path: string;
  fields: Field[];
  columns: Column[];
  canEdit: boolean;
  canCreate?: boolean;
  canUpdate?: boolean;
  canDelete?: boolean;
  editableFields?: (row: Row) => Field[];
  deletable?: (row: Row) => boolean;
  actions?: (row: Row, reload: () => Promise<void>) => React.ReactNode;
}) {
  const t = useTranslations("resource");
  const common = useTranslations("common");
  const { errorText } = useMessages();
  const { data, error, reload } = useLoad(() => request<Row[]>("GET", path), path);
  const [editing, setEditing] = useState<Row | "new">();
  const [failure, setFailure] = useState<string>();
  const hasActions = canUpdate || canDelete || Boolean(actions);

  async function remove(row: Row) {
    setFailure(undefined);
    try {
      await request("DELETE", `${path}/${row.id}`);
    } catch (caught) {
      setFailure(errorText(caught));
    }
    await reload();
  }

  const row = editing === "new" ? undefined : editing;
  return (
    <div className="flex flex-col gap-4">
      {(error || failure) && <Notice tone="error">{error ?? failure}</Notice>}
      {canCreate && !editing && (
        <Button className="self-start" onClick={() => setEditing("new")}>
          {t("add")}
        </Button>
      )}
      {editing && (
        <Card title={row ? t("edit") : t("add")}>
          <RecordForm
            key={row?.id ?? "new"}
            fields={row && editableFields ? editableFields(row) : fields}
            row={row}
            submitLabel={row ? common("save") : t("add")}
            onCancel={() => setEditing(undefined)}
            onSubmit={async (body) => {
              await request(row ? "PATCH" : "POST", row ? `${path}/${row.id}` : path, body);
              setEditing(undefined);
              await reload();
            }}
          />
        </Card>
      )}
      {!data ? (
        !error && <p className="text-sm text-muted">{common("loading")}</p>
      ) : data.length === 0 ? (
        <p className="text-sm text-muted">{t("empty")}</p>
      ) : (
        <Table head={[...columns.map((c) => c.label), ...(hasActions ? [t("actions")] : [])]}>
          {data.map((item) => (
            <tr key={item.id}>
              {columns.map((column) => (
                <td key={column.label}>{column.render(item)}</td>
              ))}
              {hasActions && (
                <td>
                  <div className="flex flex-wrap gap-2">
                    {actions?.(item, reload)}
                    {canUpdate && (
                      <Button
                        variant="secondary"
                        className="min-h-8 px-3 text-xs"
                        onClick={() => setEditing(item)}
                      >
                        {t("edit")}
                      </Button>
                    )}
                    {canDelete && (deletable?.(item) ?? true) && (
                      <ConfirmButton
                        label={t("delete")}
                        confirm={t("confirm")}
                        onConfirm={() => void remove(item)}
                      />
                    )}
                  </div>
                </td>
              )}
            </tr>
          ))}
        </Table>
      )}
    </div>
  );
}
