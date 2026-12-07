"use client";

import { useTranslations } from "next-intl";
import { useState } from "react";
import { RecordForm } from "@/components/resource";
import { Button, ConfirmButton, Notice } from "@/components/ui";
import { request, type Schemas } from "@/lib/api/client";
import { useMessages } from "@/lib/forms";
import { useDisplay } from "@/lib/format";
import { useLoad } from "@/lib/use-load";

/** Identity documents. Numbers stay masked until someone asks to see one, which is recorded. */
export function Documents({ guest, onChange }: { guest: string; onChange?: () => unknown }) {
  const t = useTranslations("register");
  const r = useTranslations("resource");
  const { option, day } = useDisplay();
  const { errorText } = useMessages();
  const [shown, setShown] = useState<Record<string, string>>({});
  const [failure, setFailure] = useState<string>();
  const path = `/guests/${guest}/documents`;
  const { data, error, reload } = useLoad(
    () => request<Schemas["IdentityDocument"][]>("GET", path),
    guest,
  );

  async function act(action: () => Promise<unknown>) {
    setFailure(undefined);
    try {
      await action();
    } catch (caught) {
      setFailure(errorText(caught));
    }
  }
  const changed = async () => {
    await reload();
    await onChange?.();
  };

  return (
    <div className="flex flex-col gap-3 text-sm">
      {(error || failure) && <Notice tone="error">{error ?? failure}</Notice>}
      <ul className="flex flex-col gap-2">
        {data?.map((document) => (
          <li key={document.id} className="flex flex-wrap items-center gap-2">
            <span>
              {option(document.type)} · {document.issuing_country} ·{" "}
              <span className="tabular-nums">{shown[document.id] ?? document.masked}</span>
              {document.expires_on && ` · ${day(document.expires_on)}`}
            </span>
            {!shown[document.id] && (
              <Button
                variant="secondary"
                className="min-h-8 px-3 text-xs"
                onClick={() =>
                  void act(async () => {
                    const { number } = await request<{ number: string }>(
                      "POST",
                      `${path}/${document.id}/reveal`,
                    );
                    setShown((all) => ({ ...all, [document.id]: number }));
                  })
                }
              >
                {t("reveal")}
              </Button>
            )}
            <ConfirmButton
              label={r("delete")}
              confirm={r("confirm")}
              onConfirm={() =>
                void act(async () => {
                  await request("DELETE", `${path}/${document.id}`);
                  await changed();
                })
              }
            />
          </li>
        ))}
      </ul>
      <RecordForm
        fields={[
          {
            name: "type",
            type: "select",
            required: true,
            initial: "passport",
            options: ["passport", "id_card", "other"].map((v) => ({ value: v, label: option(v) })),
          },
          { name: "number", required: true },
          { name: "issuing_country", required: true, hint: "PT, ES, AO…" },
          { name: "expires_on", type: "date", nullable: true },
        ]}
        submitLabel={t("addDocument")}
        onSubmit={async (body) => {
          await request("POST", path, body);
          await changed();
        }}
      />
    </div>
  );
}
