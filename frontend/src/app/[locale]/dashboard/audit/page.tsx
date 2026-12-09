"use client";

import { useFormatter, useTranslations } from "next-intl";
import { useState } from "react";
import { Button, Input, Notice, PageTitle, Select, Table } from "@/components/ui";
import { Link } from "@/i18n/navigation";
import { request, type Schemas } from "@/lib/api/client";
import { useDisplay } from "@/lib/format";
import { useMessages } from "@/lib/forms";
import { useSession } from "@/lib/session";
import { useLoad } from "@/lib/use-load";

const AREAS = ["access", "money", "bookings", "guests", "operations", "setup"];

type Entry = Schemas["AuditLog"];
type Page = { next: string | null; results: Entry[] };
type Focus = { person?: { id: string; name: string }; record?: { type: string; id: string } };

const cursorOf = (next: string | null) =>
  next ? new URL(next).searchParams.get("cursor") : null;

export default function AuditPage() {
  const t = useTranslations("audit");
  const f = useTranslations("f");
  const common = useTranslations("common");
  const errors = useTranslations("errors");
  const format = useFormatter();
  const { option } = useDisplay();
  const { errorText } = useMessages();
  const { me, can } = useSession();
  const [area, setArea] = useState("");
  const [from, setFrom] = useState("");
  const [to, setTo] = useState("");
  const [focus, setFocus] = useState<Focus>({});
  // Older pages belong to one set of filters; they are dropped when the filters change.
  const [older, setOlder] = useState<Page & { search: string }>();
  const [failure, setFailure] = useState<string>();

  const search = new URLSearchParams(
    Object.entries({
      area,
      date_from: from,
      date_to: to,
      actor: focus.person?.id,
      object_type: focus.record?.type,
      object_id: focus.record?.id,
    }).filter((pair): pair is [string, string] => Boolean(pair[1])),
  ).toString();
  const { data, error } = useLoad(
    async () => ({ search, ...(await request<Page>("GET", `/audit-logs?${search}`)) }),
    search,
  );

  if (!can("audit.view")) return <Notice tone="error">{errors("permission_denied")}</Notice>;

  const first = data?.search === search ? data : undefined;
  const extra = older?.search === search ? older : undefined;
  const rows = first ? [...first.results, ...(extra?.results ?? [])] : undefined;
  const next = extra ? extra.next : (first?.next ?? null);

  async function loadOlder() {
    const query = new URLSearchParams(search);
    query.set("cursor", cursorOf(next) ?? "");
    try {
      const page = await request<Page>("GET", `/audit-logs?${query}`);
      setFailure(undefined);
      setOlder({ search, next: page.next, results: [...(extra?.results ?? []), ...page.results] });
    } catch (caught) {
      setFailure(errorText(caught));
    }
  }

  function label(action: string) {
    const known = `actions.${action.replace(".", "_")}`;
    if (t.has(known)) return t(known);
    const [record, verb] = action.split(".");
    return t.has(`objects.${record}`) && t.has(`verbs.${verb}`)
      ? `${t(`objects.${record}`)} · ${t(`verbs.${verb}`)}`
      : action;
  }

  function show(value: unknown): string {
    if (value === null || value === undefined || value === "") return "—";
    if (typeof value === "boolean") return common(value ? "yes" : "no");
    if (Array.isArray(value)) return value.map(show).join(", ") || "—";
    if (typeof value === "object") {
      const pair = value as Record<string, unknown>;
      if ("from" in pair && "to" in pair) return `${show(pair.from)} → ${show(pair.to)}`;
      return JSON.stringify(pair);
    }
    return option(String(value));
  }

  const fieldName = (key: string) => (f.has(key) ? f(key) : key);

  const when = (iso: string) =>
    format.dateTime(new Date(iso), {
      dateStyle: "medium",
      timeStyle: "short",
      timeZone: me.hotel?.timezone || undefined,
    });

  return (
    <>
      <PageTitle>{t("title")}</PageTitle>
      <p className="-mt-4 mb-6 text-sm text-muted">{t("hint")}</p>
      <div className="mb-4 grid gap-4 sm:grid-cols-3">
        <Select label={t("area")} value={area} onChange={(e) => setArea(e.target.value)}>
          <option value="">{t("allAreas")}</option>
          {AREAS.map((code) => (
            <option key={code} value={code}>
              {t(`areas.${code}`)}
            </option>
          ))}
        </Select>
        <Input label={t("from")} type="date" value={from} onChange={(e) => setFrom(e.target.value)} />
        <Input label={t("to")} type="date" value={to} onChange={(e) => setTo(e.target.value)} />
      </div>
      {(focus.person || focus.record) && (
        <div className="mb-4 flex flex-wrap items-center gap-3 text-sm">
          <span>
            {focus.person
              ? t("showingPerson", { name: focus.person.name })
              : t("showingRecord")}
          </span>
          <Button variant="secondary" className="min-h-8 px-3 text-xs" onClick={() => setFocus({})}>
            {t("clear")}
          </Button>
        </div>
      )}
      {(error || failure) && <Notice tone="error">{failure ?? error}</Notice>}
      {!rows ? (
        !error && <p className="text-sm text-muted">{common("loading")}</p>
      ) : rows.length === 0 ? (
        <p className="text-sm text-muted">{t("empty")}</p>
      ) : (
        <Table head={[t("when"), t("who"), t("what")]}>
          {rows.map((entry) => {
            const changes = Object.entries((entry.changes ?? {}) as Record<string, unknown>);
            const person = entry.actor
              ? { id: entry.actor, name: entry.actor_name || entry.actor_email || entry.actor }
              : undefined;
            return (
              <tr key={entry.id} className="align-top">
                <td className="whitespace-nowrap">{when(entry.at)}</td>
                <td>
                  {person ? (
                    <button
                      type="button"
                      title={t("onlyPerson")}
                      className="text-left underline"
                      onClick={() => setFocus({ person })}
                    >
                      {person.name}
                    </button>
                  ) : (
                    <span className="text-muted">{t("noUser")}</span>
                  )}
                </td>
                <td>
                  <strong className="font-medium">{label(entry.action)}</strong>
                  {entry.changes_hidden && (
                    <span className="block text-muted">{t("hidden")}</span>
                  )}
                  {(changes.length > 0 || entry.ip) && (
                    <details className="mt-1">
                      <summary className="cursor-pointer text-xs text-muted">{t("details")}</summary>
                      <dl className="mt-2 grid grid-cols-[auto_1fr] gap-x-3 gap-y-1 text-xs break-all">
                        {changes.map(([key, value]) => (
                          <div key={key} className="contents">
                            <dt className="text-muted">{fieldName(key)}</dt>
                            <dd>
                              {key === "fields" && Array.isArray(value)
                                ? value.map((name) => fieldName(String(name))).join(", ")
                                : show(value)}
                            </dd>
                          </div>
                        ))}
                        {entry.ip && (
                          <>
                            <dt className="text-muted">{t("ip")}</dt>
                            <dd>{entry.ip}</dd>
                          </>
                        )}
                      </dl>
                    </details>
                  )}
                  <span className="mt-1 flex flex-wrap gap-3 text-xs">
                    {entry.object_id && (
                      <button
                        type="button"
                        className="underline"
                        onClick={() =>
                          setFocus({
                            record: { type: entry.object_type ?? "", id: entry.object_id ?? "" },
                          })
                        }
                      >
                        {t("history")}
                      </button>
                    )}
                    {entry.object_type === "reservations.reservation" &&
                      can("reservations.view") && (
                        <Link
                          href={`/dashboard/reservations/${entry.object_id}`}
                          className="underline"
                        >
                          {t("openBooking")}
                        </Link>
                      )}
                  </span>
                </td>
              </tr>
            );
          })}
        </Table>
      )}
      {rows && next && (
        <Button variant="secondary" className="mt-4" onClick={() => void loadOlder()}>
          {t("older")}
        </Button>
      )}
    </>
  );
}
