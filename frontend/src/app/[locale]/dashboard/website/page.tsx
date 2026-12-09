"use client";

import { useTranslations } from "next-intl";
import { useState } from "react";
import { RecordForm, Resource, type Field, type Row } from "@/components/resource";
import {
  Button,
  Card,
  Checkbox,
  ConfirmButton,
  Notice,
  PageTitle,
  Tabs,
  inputClass,
} from "@/components/ui";
import { Link } from "@/i18n/navigation";
import { request, type Schemas } from "@/lib/api/client";
import { useMessages } from "@/lib/forms";
import { useDisplay } from "@/lib/format";
import { useSession } from "@/lib/session";
import { useLoad } from "@/lib/use-load";

const TABS = ["booking", "content", "photos", "testimonials"] as const;
type Tab = (typeof TABS)[number];

export default function WebsitePage() {
  const t = useTranslations("web");
  const { me } = useSession();
  const [tab, setTab] = useState<Tab>("booking");
  const canEdit = me.permissions.includes("hotel.configure");

  return (
    <>
      <PageTitle>{t("title")}</PageTitle>
      <p className="mb-4">
        <Link href="/" target="_blank" className="text-sm text-bronze underline">
          {t("view")}
        </Link>
      </p>
      <Tabs
        tabs={TABS.map((key) => ({ key, label: t(`tabs.${key}`) }))}
        value={tab}
        onChange={setTab}
      />
      {tab === "booking" && <Booking canEdit={canEdit} />}
      {tab === "content" && <Content />}
      {tab === "photos" && <Photos canEdit={canEdit} />}
      {tab === "testimonials" && <Testimonials canEdit={canEdit} />}
    </>
  );
}

function SiteForm({ fields, onSaved }: { fields: Field[]; onSaved?: () => void }) {
  const common = useTranslations("common");
  const { data, error, reload } = useLoad(() => request<Row>("GET", "/website"), "site");
  const [saved, setSaved] = useState(false);
  if (!data) return error ? <Notice tone="error">{error}</Notice> : <p>{common("loading")}</p>;
  return (
    <div className="flex flex-col gap-3">
      {saved && <Notice tone="ok">{common("saved")}</Notice>}
      <RecordForm
        fields={fields}
        row={data}
        submitLabel={common("save")}
        onSubmit={async (body) => {
          setSaved(false);
          await request("PATCH", "/website", body);
          setSaved(true);
          await reload();
          onSaved?.();
        }}
      />
    </div>
  );
}

function Booking({ canEdit }: { canEdit: boolean }) {
  const t = useTranslations("web");
  const { errorText } = useMessages();
  const { data, error, reload } = useLoad(
    () => request<Schemas["GoLive"]>("GET", "/website/go-live"),
    "go-live",
  );
  const [failure, setFailure] = useState<string>();
  const ready = data?.items.every((item) => item.ok);

  async function set(live: boolean) {
    setFailure(undefined);
    try {
      await request("POST", "/website/go-live", { live });
    } catch (caught) {
      setFailure(errorText(caught));
    }
    await reload();
  }

  return (
    <div className="flex flex-col gap-5">
      {(error || failure) && <Notice tone="error">{error ?? failure}</Notice>}
      {data && (
        <Card title={t("check")}>
          <ul className="mb-4 flex flex-col gap-2 text-sm">
            {data.items.map((item) => (
              <li key={item.code} className={item.ok ? "text-ok" : "text-danger"}>
                <span aria-hidden>{item.ok ? "✓ " : "✕ "}</span>
                {t(`items.${item.code}`)}
              </li>
            ))}
          </ul>
          <p className="mb-4 text-sm text-muted">{t("fiscal")}</p>
          <Notice tone={data.live ? "ok" : "info"}>{t(data.live ? "live" : "closed")}</Notice>
          {canEdit && (
            <div className="mt-3">
              {data.live ? (
                <Button variant="danger" onClick={() => void set(false)}>
                  {t("close")}
                </Button>
              ) : (
                <Button disabled={!ready} onClick={() => void set(true)}>
                  {t("open")}
                </Button>
              )}
            </div>
          )}
        </Card>
      )}
      <Card>
        <SiteForm
          onSaved={() => void reload()}
          fields={[
            { name: "pay_at_hotel", type: "checkbox" },
            { name: "bank_transfer", type: "checkbox" },
            { name: "bank_details", type: "textarea" },
            { name: "transfer_days", type: "number" },
          ]}
        />
      </Card>
    </div>
  );
}

function Content() {
  return (
    <Card>
      <SiteForm
        fields={[
          { name: "tagline", type: "i18n" },
          { name: "description", type: "i18ntext" },
          { name: "dining", type: "i18ntext" },
          { name: "location", type: "i18ntext" },
          { name: "map_url" },
          { name: "privacy_policy", type: "i18ntext" },
          { name: "terms", type: "i18ntext" },
        ]}
      />
    </Card>
  );
}

function Photos({ canEdit }: { canEdit: boolean }) {
  const t = useTranslations("web");
  const resource = useTranslations("resource");
  const { errorText } = useMessages();
  const { data, error, reload } = useLoad(
    () => request<Schemas["SitePhoto"][]>("GET", "/website/photos"),
    "photos",
  );
  const [hero, setHero] = useState(false);
  const [failure, setFailure] = useState<string>();

  async function run(action: Promise<unknown>) {
    setFailure(undefined);
    try {
      await action;
    } catch (caught) {
      setFailure(errorText(caught));
    }
    await reload();
  }

  return (
    <div className="flex flex-col gap-4">
      {(error || failure) && <Notice tone="error">{error ?? failure}</Notice>}
      {canEdit && (
        <Card>
          <label className="flex flex-col gap-1.5 text-sm font-medium">
            {t("upload")}
            <input
              type="file"
              accept="image/jpeg,image/png,image/webp"
              className={`${inputClass} py-2`}
              onChange={(event) => {
                const file = event.target.files?.[0];
                if (!file) return;
                const form = new FormData();
                form.append("image", file);
                form.append("is_hero", String(hero));
                event.target.value = "";
                void run(request("POST", "/website/photos", form));
              }}
            />
          </label>
          <Checkbox label={t("heroNew")} checked={hero} onChange={(e) => setHero(e.target.checked)} />
        </Card>
      )}
      <ul className="grid gap-4 sm:grid-cols-3">
        {data?.map((photo) => (
          <li key={photo.id} className="flex flex-col gap-2">
            {/* eslint-disable-next-line @next/next/no-img-element */}
            <img src={photo.url} alt="" className="aspect-[3/2] w-full rounded-lg object-cover" />
            {photo.is_hero && <p className="text-xs text-muted">{t("hero")}</p>}
            {canEdit && (
              <ConfirmButton
                label={resource("delete")}
                confirm={resource("confirm")}
                onConfirm={() => void run(request("DELETE", `/website/photos/${photo.id}`))}
              />
            )}
          </li>
        ))}
      </ul>
    </div>
  );
}

function Testimonials({ canEdit }: { canEdit: boolean }) {
  const t = useTranslations("web");
  const f = useTranslations("f");
  const common = useTranslations("common");
  const { text } = useDisplay();
  return (
    <div className="flex flex-col gap-4">
      <Notice>{t("testimonialsHint")}</Notice>
      <Resource
        path="/website/testimonials"
        canEdit={canEdit}
        fields={[
          { name: "quote", type: "i18ntext", required: true },
          { name: "author", required: true },
          { name: "source" },
          { name: "sort_order", type: "number", initial: 0 },
          { name: "is_published", type: "checkbox" },
        ]}
        columns={[
          { label: f("author"), render: (row) => String(row.author) },
          { label: f("quote"), render: (row) => text(row.quote) },
          { label: f("is_published"), render: (row) => common(row.is_published ? "yes" : "no") },
        ]}
      />
    </div>
  );
}
