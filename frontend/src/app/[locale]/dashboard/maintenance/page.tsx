"use client";

import { useTranslations } from "next-intl";
import { useState } from "react";
import { RecordForm, type Row } from "@/components/resource";
import { Button, Card, inputClass, Notice, PageTitle, Table } from "@/components/ui";
import { request, type Schemas } from "@/lib/api/client";
import { useMessages } from "@/lib/forms";
import { useDisplay } from "@/lib/format";
import { useSession } from "@/lib/session";
import { useLoad } from "@/lib/use-load";

const STATUSES = ["open", "in_progress", "resolved", "cancelled"];

export default function MaintenancePage() {
  const t = useTranslations("maintenance");
  const f = useTranslations("f");
  const common = useTranslations("common");
  const errors = useTranslations("errors");
  const { option } = useDisplay();
  const { errorText } = useMessages();
  const { can } = useSession();
  const [blocking, setBlocking] = useState<Schemas["Maintenance"]>();
  const [message, setMessage] = useState<{ tone: "ok" | "error"; text: string }>();
  const [noting, setNoting] = useState<string>();
  const { data, error, reload } = useLoad(async () => {
    const [requests, rooms, staff] = await Promise.all([
      request<Schemas["Maintenance"][]>("GET", "/maintenance/requests"),
      can("rooms.view") ? request<Row[]>("GET", "/rooms") : Promise.resolve([]),
      can("maintenance.work")
        ? request<Schemas["Assignee"][]>("GET", "/maintenance/staff")
        : Promise.resolve([]),
    ]);
    return { requests, rooms, staff };
  });

  if (!can("maintenance.report")) return <Notice tone="error">{errors("permission_denied")}</Notice>;

  async function act(action: () => Promise<unknown>, done?: string) {
    setMessage(undefined);
    try {
      await action();
      if (done) setMessage({ tone: "ok", text: done });
    } catch (caught) {
      setMessage({ tone: "error", text: errorText(caught) });
    }
    await reload();
  }

  return (
    <>
      <PageTitle>{t("title")}</PageTitle>
      <div className="flex flex-col gap-5">
        {(error || message) && (
          <Notice tone={message?.tone ?? "error"}>{message?.text ?? error}</Notice>
        )}
        {blocking && (
          <Card title={t("blockTitle", { room: blocking.room_number })}>
            <p className="mb-4 text-sm text-muted">{t("blockHint")}</p>
            <RecordForm
              key={blocking.id}
              fields={[
                { name: "start", type: "date", required: true },
                { name: "end", type: "date", required: true, hint: t("endHint") },
              ]}
              submitLabel={t("block")}
              onCancel={() => setBlocking(undefined)}
              onSubmit={async (body) => {
                await request("POST", `/maintenance/requests/${blocking.id}/block`, body);
                setBlocking(undefined);
                setMessage({ tone: "ok", text: t("blocked") });
              }}
            />
          </Card>
        )}
        {!data ? (
          !error && <p className="text-sm text-muted">{common("loading")}</p>
        ) : data.requests.length === 0 ? (
          <p className="text-sm text-muted">{t("empty")}</p>
        ) : (
          <Table head={[f("room"), f("title"), f("priority"), f("status"), ""]}>
            {data.requests.map((item) => (
              <tr key={item.id}>
                <td>
                  <strong>{item.room_number}</strong>
                </td>
                <td>
                  {item.title}
                  <span className="block text-muted">{option(item.type ?? "repair")}</span>
                  {item.comments.map((comment) => (
                    <span key={comment.id} className="mt-1 block">
                      {comment.body} <span className="text-muted">· {comment.author_name}</span>
                    </span>
                  ))}
                  {noting === item.id ? (
                    <form
                      className="mt-2 flex gap-2"
                      onSubmit={(event) => {
                        event.preventDefault();
                        const input = event.currentTarget.elements.namedItem(
                          "body",
                        ) as HTMLInputElement;
                        void act(async () => {
                          await request("POST", `/maintenance/requests/${item.id}/comments`, {
                            body: input.value,
                          });
                          setNoting(undefined);
                        });
                      }}
                    >
                      <input
                        name="body"
                        required
                        autoFocus
                        aria-label={f("notes")}
                        className={inputClass}
                      />
                      <Button type="submit" variant="secondary">
                        {common("save")}
                      </Button>
                    </form>
                  ) : (
                    <button
                      type="button"
                      className="mt-1 block text-xs underline"
                      onClick={() => setNoting(item.id)}
                    >
                      {t("addNote")}
                    </button>
                  )}
                  {can("maintenance.work") ? (
                    <select
                      aria-label={`${t("assignee")}: ${item.title}`}
                      className={`${inputClass} mt-2 min-w-40`}
                      value={item.assignee ?? ""}
                      onChange={(event) =>
                        void act(() =>
                          request("PATCH", `/maintenance/requests/${item.id}`, {
                            assignee: event.target.value || null,
                          }),
                        )
                      }
                    >
                      <option value="">{t("unassigned")}</option>
                      {data.staff.map((person) => (
                        <option key={person.id} value={person.id}>
                          {person.full_name}
                        </option>
                      ))}
                    </select>
                  ) : (
                    item.assignee_name && (
                      <span className="block text-muted">{item.assignee_name}</span>
                    )
                  )}
                </td>
                <td>{option(item.priority ?? "normal")}</td>
                <td>
                  {can("maintenance.work") ? (
                    <select
                      aria-label={`${f("status")}: ${item.title}`}
                      className={`${inputClass} min-w-36`}
                      value={item.status}
                      onChange={(event) =>
                        void act(() =>
                          request("PATCH", `/maintenance/requests/${item.id}`, {
                            status: event.target.value,
                          }),
                        )
                      }
                    >
                      {STATUSES.map((status) => (
                        <option key={status} value={status}>
                          {option(status)}
                        </option>
                      ))}
                    </select>
                  ) : (
                    option(item.status)
                  )}
                </td>
                <td>
                  {can("maintenance.block") && ["open", "in_progress"].includes(item.status) && (
                    <div className="flex flex-wrap gap-2">
                      <Button
                        variant="secondary"
                        className="min-h-8 px-3 text-xs"
                        onClick={() => setBlocking(item)}
                      >
                        {t("block")}
                      </Button>
                      <Button
                        variant="secondary"
                        className="min-h-8 px-3 text-xs"
                        onClick={() =>
                          void act(
                            () => request("DELETE", `/maintenance/requests/${item.id}/block`),
                            t("unblocked"),
                          )
                        }
                      >
                        {t("unblock")}
                      </Button>
                    </div>
                  )}
                </td>
              </tr>
            ))}
          </Table>
        )}
        {data && data.rooms.length > 0 && (
          <Card title={t("report")}>
            <RecordForm
              fields={[
                {
                  name: "room",
                  type: "select",
                  required: true,
                  options: data.rooms.map((r) => ({ value: r.id, label: String(r.number) })),
                },
                {
                  name: "type",
                  type: "select",
                  required: true,
                  initial: "repair",
                  options: ["repair", "block"].map((v) => ({ value: v, label: option(v) })),
                },
                { name: "title", required: true },
                {
                  name: "priority",
                  type: "select",
                  required: true,
                  initial: "normal",
                  options: ["low", "normal", "high", "urgent"].map((v) => ({
                    value: v,
                    label: option(v),
                  })),
                },
                { name: "description", type: "textarea" },
              ]}
              submitLabel={t("report")}
              onSubmit={async (body) => {
                await request("POST", "/maintenance/requests", body);
                await reload();
              }}
            />
          </Card>
        )}
      </div>
    </>
  );
}
