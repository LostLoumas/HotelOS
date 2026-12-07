"use client";

import { useFormatter, useTranslations } from "next-intl";
import { useState } from "react";
import { RecordForm, type Row } from "@/components/resource";
import { Button, Card, Input, inputClass, Notice, PageTitle, Table, Tabs } from "@/components/ui";
import { request, type Schemas } from "@/lib/api/client";
import { useMessages } from "@/lib/forms";
import { today, useDisplay } from "@/lib/format";
import { useSession } from "@/lib/session";
import { useLoad } from "@/lib/use-load";

const small = "min-h-8 px-3 text-xs";
type Task = Schemas["Task"];

export default function HousekeepingPage() {
  const t = useTranslations("hk");
  const errors = useTranslations("errors");
  const { can } = useSession();
  const [tab, setTab] = useState<"tasks" | "rooms">("tasks");

  if (!can("housekeeping.view")) return <Notice tone="error">{errors("permission_denied")}</Notice>;
  return (
    <>
      <PageTitle>{t("title")}</PageTitle>
      <Tabs
        tabs={[
          { key: "tasks", label: t("tasks") },
          { key: "rooms", label: t("rooms") },
        ]}
        value={tab}
        onChange={setTab}
      />
      {tab === "tasks" ? <Tasks /> : <Board />}
    </>
  );
}

function Tasks() {
  const t = useTranslations("hk");
  const common = useTranslations("common");
  const { option } = useDisplay();
  const { errorText } = useMessages();
  const { can } = useSession();
  const manage = can("housekeeping.manage");
  const [date, setDate] = useState(today);
  const [message, setMessage] = useState<{ tone: "ok" | "error"; text: string }>();
  const { data, error, reload } = useLoad(async () => {
    const [tasks, staff, rooms] = await Promise.all([
      request<Task[]>("GET", `/housekeeping/tasks?date=${date}`),
      manage ? request<Schemas["Assignee"][]>("GET", "/housekeeping/staff") : Promise.resolve([]),
      manage ? request<Row[]>("GET", "/rooms") : Promise.resolve([]),
    ]);
    return { tasks, staff, rooms };
  }, date);

  async function act(action: () => Promise<string | void>) {
    setMessage(undefined);
    try {
      const done = await action();
      if (done) setMessage({ tone: "ok", text: done });
    } catch (caught) {
      setMessage({ tone: "error", text: errorText(caught) });
    }
    await reload();
  }

  return (
    <div className="flex flex-col gap-5">
      <div className="flex flex-wrap items-end gap-3">
        <Input label={t("day")} type="date" value={date} onChange={(e) => setDate(e.target.value)} />
        {manage && (
          <Button
            variant="secondary"
            onClick={() =>
              void act(async () => {
                const { created } = await request<{ created: number }>(
                  "POST",
                  "/housekeeping/schedule",
                  { date },
                );
                return t("planned", { count: created });
              })
            }
          >
            {t("plan")}
          </Button>
        )}
      </div>
      {(error || message) && (
        <Notice tone={message?.tone ?? "error"}>{message?.text ?? error}</Notice>
      )}
      {!data ? (
        !error && <p className="text-sm text-muted">{common("loading")}</p>
      ) : data.tasks.length === 0 ? (
        <p className="text-sm text-muted">{t("empty")}</p>
      ) : (
        <ul className="flex flex-col gap-3">
          {data.tasks.map((task) => (
            <TaskCard key={task.id} task={task} staff={data.staff} act={act} />
          ))}
        </ul>
      )}
      {data && manage && (
        <Card title={t("add")}>
          <RecordForm
            key={date}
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
                initial: "departure",
                options: ["departure", "stayover", "deep", "inspection"].map((v) => ({
                  value: v,
                  label: option(v),
                })),
              },
              { name: "date", type: "date", required: true, initial: date },
              { name: "notes", type: "textarea" },
            ]}
            submitLabel={t("add")}
            onSubmit={async (body) => {
              await request("POST", "/housekeeping/tasks", body);
              await reload();
            }}
          />
        </Card>
      )}
    </div>
  );
}

function TaskCard({
  task,
  staff,
  act,
}: {
  task: Task;
  staff: Schemas["Assignee"][];
  act: (action: () => Promise<string | void>) => Promise<void>;
}) {
  const t = useTranslations("hk");
  const f = useTranslations("f");
  const format = useFormatter();
  const { option } = useDisplay();
  const { can } = useSession();
  const [note, setNote] = useState("");
  const status = task.status ?? "pending";
  const url = `/housekeeping/tasks/${task.id}`;
  const post = (path: string, body: Record<string, unknown>) =>
    void act(async () => {
      await request("POST", `${url}/${path}`, { ...body, note });
      setNote("");
    });
  const canWork = can("housekeeping.work") && ["pending", "in_progress"].includes(status);
  const canInspect = can("housekeeping.inspect") && status === "done";

  return (
    <li className="rounded-xl border border-line bg-surface p-4 text-sm">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <p>
          <strong className="font-display text-xl">{task.room_number}</strong>{" "}
          {option(task.type)}
          {task.priority === "high" && (
            <span className="ml-2 text-danger">{t("arrivalToday")}</span>
          )}
        </p>
        <p className="text-muted">{option(status)}</p>
      </div>
      {task.notes && <p className="mt-1">{task.notes}</p>}
      {can("housekeeping.manage") ? (
        <select
          aria-label={`${t("assignee")}: ${task.room_number}`}
          className={`${inputClass} mt-2 max-w-64`}
          value={task.assignee ?? ""}
          onChange={(event) =>
            void act(async () => {
              await request("PATCH", url, { assignee: event.target.value || null });
            })
          }
        >
          <option value="">{t("unassigned")}</option>
          {staff.map((person) => (
            <option key={person.id} value={person.id}>
              {person.full_name}
            </option>
          ))}
        </select>
      ) : (
        <p className="text-muted">{task.assignee_name || t("unassigned")}</p>
      )}
      {(canWork || canInspect) && (
        <div className="mt-3 flex flex-wrap items-center gap-2">
          <input
            aria-label={f("notes")}
            placeholder={f("notes")}
            className={`${inputClass} max-w-64`}
            value={note}
            onChange={(e) => setNote(e.target.value)}
          />
          {canWork && status === "pending" && (
            <Button
              variant="secondary"
              className={small}
              onClick={() => post("status", { status: "in_progress" })}
            >
              {t("start")}
            </Button>
          )}
          {canWork && (
            <Button className={small} onClick={() => post("status", { status: "done" })}>
              {t("done")}
            </Button>
          )}
          {canInspect && (
            <>
              <Button className={small} onClick={() => post("inspection", { passed: true })}>
                {t("pass")}
              </Button>
              <Button
                variant="danger"
                className={small}
                onClick={() => post("inspection", { passed: false })}
              >
                {t("fail")}
              </Button>
            </>
          )}
        </div>
      )}
      {task.events.length > 1 && (
        <details className="mt-3 text-muted">
          <summary className="cursor-pointer">{t("history")}</summary>
          <ul className="mt-1">
            {task.events.map((event, index) => (
              <li key={index}>
                {format.dateTime(new Date(event.created_at!), {
                  dateStyle: "short",
                  timeStyle: "short",
                })}{" "}
                · {option(event.to_status)}
                {event.actor_name && ` · ${event.actor_name}`}
                {event.note && ` · ${event.note}`}
              </li>
            ))}
          </ul>
        </details>
      )}
    </li>
  );
}

function Board() {
  const t = useTranslations("hk");
  const f = useTranslations("f");
  const common = useTranslations("common");
  const { option } = useDisplay();
  const { data, error } = useLoad(() =>
    request<Schemas["BoardRoom"][]>("GET", "/housekeeping/rooms"),
  );
  if (error) return <Notice tone="error">{error}</Notice>;
  if (!data) return <p className="text-sm text-muted">{common("loading")}</p>;
  return (
    <Table head={[f("room"), f("category"), f("status"), t("cleaning")]}>
      {data.map((room) => (
        <tr key={room.id}>
          <td>
            <strong>{room.number}</strong>
          </td>
          <td>{room.category}</td>
          <td>
            {option(room.status)}
            {room.departing && <span className="block text-muted">{t("departing")}</span>}
          </td>
          <td>{option(room.housekeeping_status)}</td>
        </tr>
      ))}
    </Table>
  );
}
