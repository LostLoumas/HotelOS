"use client";

import { useTranslations } from "next-intl";
import { useState } from "react";
import { Resource, type Row } from "@/components/resource";
import { Button, Card, ConfirmButton, Notice, PageTitle, Tabs } from "@/components/ui";
import { request, type Schemas } from "@/lib/api/client";
import { useMessages } from "@/lib/forms";
import { useDisplay } from "@/lib/format";
import { useSession } from "@/lib/session";
import { useLoad } from "@/lib/use-load";

type Tab = "rooms" | "categories" | "amenities";

function Photos({
  categoryId,
  canEdit,
  onClose,
}: {
  categoryId: string;
  canEdit: boolean;
  onClose: () => void;
}) {
  const t = useTranslations("rooms");
  const r = useTranslations("resource");
  const common = useTranslations("common");
  const { errorText } = useMessages();
  const [failure, setFailure] = useState<string>();
  const { data, error, reload } = useLoad(
    () => request<Schemas["Category"]>("GET", `/room-categories/${categoryId}`),
    categoryId,
  );

  async function act(action: () => Promise<unknown>) {
    setFailure(undefined);
    try {
      await action();
    } catch (caught) {
      setFailure(errorText(caught));
    }
    await reload();
  }

  return (
    <Card title={t("photos")}>
      <div className="flex flex-col items-start gap-4">
        {(error || failure) && <Notice tone="error">{error ?? failure}</Notice>}
        <ul className="flex flex-wrap gap-3">
          {data?.photos.map((photo) => (
            <li key={photo.id} className="flex flex-col items-start gap-2">
              {/* eslint-disable-next-line @next/next/no-img-element -- served by the API */}
              <img src={photo.url} alt="" className="h-28 w-40 rounded-md object-cover" />
              {canEdit && (
                <ConfirmButton
                  label={r("delete")}
                  confirm={r("confirm")}
                  onConfirm={() => void act(() => request("DELETE", `/photos/${photo.id}`))}
                />
              )}
            </li>
          ))}
        </ul>
        {canEdit && (
          <label className="text-sm">
            <span className="mb-1 block font-medium">{t("addPhoto")}</span>
            <input
              type="file"
              accept="image/jpeg,image/png,image/webp"
              onChange={(event) => {
                const file = event.target.files?.[0];
                event.target.value = "";
                if (!file) return;
                const form = new FormData();
                form.append("image", file);
                void act(() => request("POST", `/room-categories/${categoryId}/photos`, form));
              }}
            />
          </label>
        )}
        <Button variant="secondary" onClick={onClose}>
          {common("back")}
        </Button>
      </div>
    </Card>
  );
}

export default function RoomsPage() {
  const t = useTranslations("rooms");
  const f = useTranslations("f");
  const common = useTranslations("common");
  const errors = useTranslations("errors");
  const { text, option } = useDisplay();
  const { can } = useSession();
  const canEdit = can("rooms.manage");
  const [tab, setTab] = useState<Tab>("rooms");
  const [photosOf, setPhotosOf] = useState<string>();
  const lookups = useLoad(
    async () => ({
      categories: await request<Row[]>("GET", "/room-categories"),
      amenities: await request<Row[]>("GET", "/amenities"),
    }),
    tab,
  );

  if (!can("rooms.view")) return <Notice tone="error">{errors("permission_denied")}</Notice>;
  const categories = (lookups.data?.categories ?? []).map((c) => ({
    value: c.id,
    label: `${c.code} · ${text(c.name)}`,
  }));
  const amenities = (lookups.data?.amenities ?? []).map((a) => ({
    value: a.id,
    label: text(a.name),
  }));
  const categoryLabel = (id: unknown) => categories.find((c) => c.value === id)?.label ?? "—";

  return (
    <>
      <PageTitle>{t("title")}</PageTitle>
      <Tabs
        tabs={(["rooms", "categories", "amenities"] as const).map((key) => ({
          key,
          label: t(key),
        }))}
        value={tab}
        onChange={(key) => {
          setTab(key);
          setPhotosOf(undefined);
        }}
      />
      {tab === "rooms" && (
        <Resource
          path="/rooms"
          canEdit={canEdit}
          fields={[
            { name: "number", required: true },
            { name: "category", type: "select", options: categories, required: true },
            { name: "floor" },
            {
              name: "service_state",
              type: "select",
              required: true,
              initial: "in_service",
              options: ["in_service", "out_of_service"].map((v) => ({ value: v, label: option(v) })),
            },
            { name: "notes", type: "textarea" },
          ]}
          columns={[
            { label: f("number"), render: (row) => <strong>{String(row.number)}</strong> },
            { label: f("category"), render: (row) => categoryLabel(row.category) },
            { label: f("floor"), render: (row) => String(row.floor || "—") },
            { label: f("service_state"), render: (row) => option(String(row.service_state)) },
          ]}
        />
      )}
      {tab === "categories" &&
        (photosOf ? (
          <Photos categoryId={photosOf} canEdit={canEdit} onClose={() => setPhotosOf(undefined)} />
        ) : (
          <Resource
            path="/room-categories"
            canEdit={canEdit}
            actions={(row) => (
              <Button
                variant="secondary"
                className="min-h-8 px-3 text-xs"
                onClick={() => setPhotosOf(row.id)}
              >
                {t("photos")}
              </Button>
            )}
            fields={[
              { name: "code", required: true },
              { name: "slug", required: true, hint: t("slugHint") },
              { name: "name", type: "i18n", required: true },
              { name: "description", type: "i18n" },
              { name: "max_occupancy", type: "number", required: true, initial: 2 },
              { name: "base_occupancy", type: "number", required: true, initial: 2 },
              { name: "max_adults", type: "number", required: true, initial: 2 },
              { name: "max_children", type: "number", required: true, initial: 0 },
              { name: "size_m2", type: "number", nullable: true },
              { name: "beds", type: "list", hint: t("bedsHint") },
              { name: "amenities", type: "multi", options: amenities },
              { name: "is_published", type: "checkbox" },
            ]}
            columns={[
              { label: f("code"), render: (row) => <strong>{String(row.code)}</strong> },
              { label: f("name"), render: (row) => text(row.name) },
              { label: f("max_occupancy"), render: (row) => String(row.max_occupancy) },
              {
                label: f("is_published"),
                render: (row) => common(row.is_published ? "yes" : "no"),
              },
            ]}
          />
        ))}
      {tab === "amenities" && (
        <Resource
          path="/amenities"
          canEdit={canEdit}
          fields={[
            { name: "code", required: true },
            { name: "name", type: "i18n", required: true },
          ]}
          columns={[
            { label: f("code"), render: (row) => String(row.code) },
            { label: f("name"), render: (row) => text(row.name) },
          ]}
        />
      )}
    </>
  );
}
