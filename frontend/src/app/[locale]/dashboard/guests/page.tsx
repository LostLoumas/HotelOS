"use client";

import { useTranslations } from "next-intl";
import { useState } from "react";
import { DataRequests } from "@/components/data-requests";
import { Input, Notice, PageTitle, Table, Tabs } from "@/components/ui";
import { Link } from "@/i18n/navigation";
import { request, type Schemas } from "@/lib/api/client";
import { useSession } from "@/lib/session";
import { useLoad } from "@/lib/use-load";

export default function GuestsPage() {
  const t = useTranslations("guests");
  const errors = useTranslations("errors");
  const { can } = useSession();
  const [tab, setTab] = useState<"guests" | "requests">("guests");

  if (!can("guests.view")) return <Notice tone="error">{errors("permission_denied")}</Notice>;
  return (
    <>
      <PageTitle>{t("title")}</PageTitle>
      {can("privacy.manage") && (
        <Tabs
          tabs={[
            { key: "guests", label: t("title") },
            { key: "requests", label: t("requests") },
          ]}
          value={tab}
          onChange={setTab}
        />
      )}
      {tab === "guests" ? <Search /> : <DataRequests />}
    </>
  );
}

function Search() {
  const t = useTranslations("guests");
  const f = useTranslations("f");
  const common = useTranslations("common");
  const [term, setTerm] = useState("");
  const { data, error } = useLoad(
    () =>
      request<Schemas["Guest"][] | { results: Schemas["Guest"][] }>(
        "GET",
        `/guests?q=${encodeURIComponent(term)}`,
      ).then((found) => (Array.isArray(found) ? found : found.results)),
    term,
  );
  return (
    <div className="flex flex-col gap-4">
      <div className="max-w-md">
        <Input label={t("search")} type="search" value={term} onChange={(e) => setTerm(e.target.value)} />
      </div>
      {error && <Notice tone="error">{error}</Notice>}
      {!data ? (
        !error && <p className="text-sm text-muted">{common("loading")}</p>
      ) : data.length === 0 ? (
        <p className="text-sm text-muted">{t("none")}</p>
      ) : (
        <Table head={[f("full_name"), f("email"), f("phone"), f("nationality")]}>
          {data.map((guest) => (
            <tr key={guest.id}>
              <td>
                <Link href={`/dashboard/guests/${guest.id}`} className="underline">
                  {guest.full_name}
                </Link>
              </td>
              <td>{guest.email || "—"}</td>
              <td>{guest.phone || "—"}</td>
              <td>{guest.nationality || "—"}</td>
            </tr>
          ))}
        </Table>
      )}
    </div>
  );
}
