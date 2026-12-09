"use client";

import { useTranslations } from "next-intl";
import { useState } from "react";
import { Documents } from "@/components/documents";
import { RecordForm, type Row } from "@/components/resource";
import { Button, Notice } from "@/components/ui";
import { request, type Schemas } from "@/lib/api/client";
import { useDisplay } from "@/lib/format";
import { useSession } from "@/lib/session";
import { useLoad } from "@/lib/use-load";

const FIELDS = [
  { name: "full_name", required: true },
  { name: "surname" },
  { name: "given_name" },
  { name: "nationality", hint: "PT, ES, AO…" },
  { name: "birth_date", type: "date" as const, nullable: true },
  { name: "birth_place" },
  { name: "residence_country", hint: "PT, ES, AO…" },
  { name: "residence_place" },
];

/** Who sleeps in a room, and what the guest register still needs about them. */
export function GuestRegister({ line, open }: { line: string; open: boolean }) {
  const t = useTranslations("register");
  const f = useTranslations("f");
  const common = useTranslations("common");
  const { option } = useDisplay();
  const { can } = useSession();
  const [editing, setEditing] = useState<string>();
  const [documents, setDocuments] = useState<string>();
  const { data, error, reload } = useLoad(
    () => request<Schemas["Occupant"][]>("GET", `/reservation-rooms/${line}/guests`),
    line,
  );
  const editable = open && can("frontdesk.operate");
  const save = (guest?: string) => async (body: Record<string, unknown>) => {
    await request("POST", `/reservation-rooms/${line}/guests`, {
      ...body,
      ...(guest ? { guest_id: guest } : {}),
    });
    setEditing(undefined);
    await reload();
  };

  if (error) return <Notice tone="error">{error}</Notice>;
  if (!data) return <p className="text-sm text-muted">{common("loading")}</p>;
  return (
    <div className="flex flex-col gap-3 text-sm">
      <ul className="divide-y divide-line">
        {data.map(({ guest, missing }) => (
          <li key={guest.id} className="py-3">
            <p>
              <strong>{guest.full_name}</strong>{" "}
              <span className="text-muted">{guest.nationality}</span>
            </p>
            {missing.length > 0 && (
              <p className="text-xs text-muted">
                {t("missing", {
                  fields: missing.map((m) => (m === "document" ? option(m) : f(m))).join(", "),
                })}
              </p>
            )}
            <div className="mt-2 flex flex-wrap gap-2">
              {editable && (
                <Button
                  variant="secondary"
                  className="min-h-8 px-3 text-xs"
                  onClick={() => setEditing(guest.id)}
                >
                  {t("details")}
                </Button>
              )}
              {can("guests.documents") && (
                <Button
                  variant="secondary"
                  className="min-h-8 px-3 text-xs"
                  aria-expanded={documents === guest.id}
                  onClick={() => setDocuments(documents === guest.id ? undefined : guest.id)}
                >
                  {t("documents")}
                </Button>
              )}
            </div>
            {editing === guest.id && (
              <div className="mt-3">
                <RecordForm
                  key={guest.id}
                  fields={FIELDS}
                  row={guest as unknown as Row}
                  submitLabel={common("save")}
                  onCancel={() => setEditing(undefined)}
                  onSubmit={save(guest.id)}
                />
              </div>
            )}
            {documents === guest.id && (
              <div className="mt-3">
                <Documents guest={guest.id!} onChange={reload} />
              </div>
            )}
          </li>
        ))}
      </ul>
      {editable &&
        (editing === "new" ? (
          <RecordForm
            fields={FIELDS}
            submitLabel={t("add")}
            onCancel={() => setEditing(undefined)}
            onSubmit={save()}
          />
        ) : (
          <Button variant="secondary" className="self-start" onClick={() => setEditing("new")}>
            {t("add")}
          </Button>
        ))}
    </div>
  );
}
