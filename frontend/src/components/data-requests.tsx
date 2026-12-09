"use client";

import { useTranslations } from "next-intl";
import { useState } from "react";
import { Button, ConfirmButton, inputClass, Notice, Table } from "@/components/ui";
import { Link } from "@/i18n/navigation";
import { download, request, type Schemas } from "@/lib/api/client";
import { useMessages } from "@/lib/forms";
import { useDisplay } from "@/lib/format";
import { useLoad } from "@/lib/use-load";

const small = "min-h-8 px-3 text-xs";

/** Requests to see, correct or erase personal data. For one guest, or all of them. */
export function DataRequests({ guest, onChange }: { guest?: string; onChange?: () => unknown }) {
  const t = useTranslations("guests");
  const f = useTranslations("f");
  const r = useTranslations("resource");
  const common = useTranslations("common");
  const { day, option } = useDisplay();
  const { errorText } = useMessages();
  const [failure, setFailure] = useState<string>();
  const [note, setNote] = useState<Record<string, string>>({});
  const { data, error, reload } = useLoad(
    () => request<Schemas["DataRequest"][]>("GET", "/data-requests"),
    guest ?? "",
  );

  async function act(action: () => Promise<unknown>) {
    setFailure(undefined);
    try {
      await action();
    } catch (caught) {
      setFailure(errorText(caught));
    }
    await reload();
    await onChange?.();
  }

  const rows = data?.filter((item) => !guest || item.guest === guest);
  return (
    <div className="flex flex-col gap-3 text-sm">
      {(error || failure) && <Notice tone="error">{error ?? failure}</Notice>}
      {guest && (
        <div className="flex flex-wrap gap-2">
          {(["access", "correction", "erasure"] as const).map((type) => (
            <Button
              key={type}
              variant="secondary"
              className={small}
              onClick={() => void act(() => request("POST", "/data-requests", { guest, type }))}
            >
              {t("record", { type: option(type) })}
            </Button>
          ))}
        </div>
      )}
      {!rows ? (
        !error && <p className="text-muted">{common("loading")}</p>
      ) : rows.length === 0 ? (
        <p className="text-muted">{t("noRequests")}</p>
      ) : (
        <Table head={[f("full_name"), f("type"), t("due"), f("status"), ""]}>
          {rows.map((item) => (
            <tr key={item.id} className="align-top">
              <td>
                <Link href={`/dashboard/guests/${item.guest}`} className="underline">
                  {item.guest_name}
                </Link>
              </td>
              <td>{option(item.type ?? "access")}</td>
              <td>{day(item.due_on)}</td>
              <td>
                {option(item.status ?? "open")}
                {item.outcome_note && <span className="block text-muted">{item.outcome_note}</span>}
              </td>
              <td>
                {item.status === "open" && (
                  <div className="flex flex-col items-start gap-2">
                    {item.type === "access" && (
                      <Button
                        className={small}
                        onClick={() =>
                          void act(() =>
                            download(
                              "POST",
                              `/data-requests/${item.id}/export`,
                              `guest-data-${item.id}.json`,
                            ),
                          )
                        }
                      >
                        {t("export")}
                      </Button>
                    )}
                    {item.type === "erasure" && (
                      <ConfirmButton
                        label={t("anonymise")}
                        confirm={r("confirm")}
                        onConfirm={() =>
                          void act(() => request("POST", `/data-requests/${item.id}/anonymise`))
                        }
                      />
                    )}
                    <input
                      aria-label={f("notes")}
                      placeholder={f("notes")}
                      className={`${inputClass} min-w-44`}
                      value={note[item.id] ?? ""}
                      onChange={(e) => setNote({ ...note, [item.id]: e.target.value })}
                    />
                    <div className="flex gap-2">
                      {(["done", "refused"] as const).map((status) => (
                        <Button
                          key={status}
                          variant="secondary"
                          className={small}
                          onClick={() =>
                            void act(() =>
                              request("POST", `/data-requests/${item.id}/resolve`, {
                                status,
                                outcome_note: note[item.id] ?? "",
                              }),
                            )
                          }
                        >
                          {t(status === "done" ? "markDone" : "refuse")}
                        </Button>
                      ))}
                    </div>
                  </div>
                )}
              </td>
            </tr>
          ))}
        </Table>
      )}
    </div>
  );
}
