"use client";

import { useTranslations } from "next-intl";
import { useRef, useState } from "react";
import { PriceLines, type Price } from "@/components/price-lines";
import type { Row } from "@/components/resource";
import { Button, Card, Input, Notice, PageTitle, Select, Textarea } from "@/components/ui";
import { routing } from "@/i18n/routing";
import { useRouter } from "@/i18n/navigation";
import { request, type Schemas } from "@/lib/api/client";
import { useMessages } from "@/lib/forms";
import { addDays, today, useDisplay } from "@/lib/format";
import { useSession } from "@/lib/session";
import { randomKey } from "@/lib/random";
import { useLoad } from "@/lib/use-load";

type RoomRequest = {
  category: string;
  rate_plan: string;
  check_in: string;
  check_out: string;
  adults: number;
  children_ages: number[];
  services: { service: string; quantity: number }[];
};
type Chosen = RoomRequest & { name: unknown; rate: unknown };
type Quote = { total: string; currency: string; unverified_tax: boolean; rooms: Price[] };

const parseAges = (value: string) =>
  value
    .split(",")
    .map((age) => age.trim())
    .filter(Boolean)
    .map(Number);

export default function NewReservationPage() {
  const t = useTranslations("booking");
  const f = useTranslations("f");
  const locales = useTranslations("locales");
  const common = useTranslations("common");
  const errors = useTranslations("errors");
  const { text, money, day, option } = useDisplay();
  const { errorText } = useMessages();
  const { can } = useSession();
  const router = useRouter();

  const [search, setSearch] = useState(() => ({
    check_in: today(),
    check_out: addDays(today(), 1),
    adults: "2",
    ages: "",
  }));
  const [results, setResults] = useState<Schemas["Availability"][]>();
  const [chosen, setChosen] = useState<Chosen[]>([]);
  const [promo, setPromo] = useState("");
  const [quote, setQuote] = useState<Quote>();
  const [guest, setGuest] = useState({
    full_name: "",
    email: "",
    phone: "",
    nationality: "",
    nif: "",
  });
  const [booking, setBooking] = useState({
    source: "phone",
    status: "confirmed",
    payment_due_at: "",
    locale: "pt-PT",
    group_name: "",
    special_requests: "",
  });
  const [error, setError] = useState<string>();
  const [busy, setBusy] = useState(false);
  // One key per distinct booking, so a repeated click cannot book twice.
  const attempt = useRef({ body: "", key: "" });
  const services = useLoad(() =>
    can("services.view") ? request<Row[]>("GET", "/services") : Promise.resolve([]),
  );

  if (!can("reservations.create"))
    return <Notice tone="error">{errors("permission_denied")}</Notice>;

  async function run(action: () => Promise<void>) {
    setBusy(true);
    setError(undefined);
    try {
      await action();
    } catch (caught) {
      setError(errorText(caught));
    }
    setBusy(false);
  }

  const rooms = (): RoomRequest[] =>
    chosen.map((room) => ({
      category: room.category,
      rate_plan: room.rate_plan,
      check_in: room.check_in,
      check_out: room.check_out,
      adults: room.adults,
      children_ages: room.children_ages,
      services: room.services,
    }));

  const find = (event: React.FormEvent) => {
    event.preventDefault();
    void run(async () => {
      const query = new URLSearchParams({
        check_in: search.check_in,
        check_out: search.check_out,
        adults: search.adults,
        children_ages: search.ages,
      });
      setResults(await request("GET", `/availability?${query}`));
    });
  };

  const price = () =>
    run(async () => {
      setQuote(undefined);
      const answer = await request<{ result: Quote }>("POST", "/quotes", {
        rooms: rooms(),
        promo_code: promo,
      });
      setQuote(answer.result);
    });

  const submit = (event: React.FormEvent) => {
    event.preventDefault();
    if (!quote) return;
    void run(async () => {
      const { payment_due_at, ...details } = booking;
      const body = {
        ...details,
        ...(booking.status === "awaiting_payment" && payment_due_at
          ? { payment_due_at: new Date(payment_due_at).toISOString() }
          : {}),
        guest,
        rooms: rooms(),
        promo_code: promo,
        expected_total: quote.total,
      };
      const serialised = JSON.stringify(body);
      if (attempt.current.body !== serialised)
        attempt.current = { body: serialised, key: randomKey() };
      const made = await request<{ id: string }>("POST", "/reservations", body, {
        "Idempotency-Key": attempt.current.key,
      });
      router.push(`/dashboard/reservations/${made.id}`);
    });
  };

  const change = (next: Chosen[]) => {
    setChosen(next);
    setQuote(undefined);
  };
  const extras = (services.data ?? []).filter((service) => service.is_active);

  return (
    <>
      <PageTitle>{t("title")}</PageTitle>
      <div className="flex flex-col gap-5">
        <Card title={t("search")}>
          <form onSubmit={find} className="grid items-end gap-4 sm:grid-cols-5">
            <Input
              label={f("check_in")}
              type="date"
              required
              value={search.check_in}
              onChange={(e) => {
                const check_in = e.target.value;
                setSearch((s) => ({
                  ...s,
                  check_in,
                  check_out: check_in && s.check_out <= check_in ? addDays(check_in, 1) : s.check_out,
                }));
              }}
            />
            <Input
              label={f("check_out")}
              type="date"
              required
              value={search.check_out}
              onChange={(e) => setSearch((s) => ({ ...s, check_out: e.target.value }))}
            />
            <Input
              label={f("adults")}
              type="number"
              min={1}
              required
              value={search.adults}
              onChange={(e) => setSearch((s) => ({ ...s, adults: e.target.value }))}
            />
            <Input
              label={f("children_ages")}
              placeholder="4, 9"
              pattern="[0-9, ]*"
              value={search.ages}
              onChange={(e) => setSearch((s) => ({ ...s, ages: e.target.value }))}
            />
            <Button type="submit" disabled={busy}>
              {t("check")}
            </Button>
          </form>
        </Card>

        {error && <Notice tone="error">{error}</Notice>}

        {results && (
          <Card title={t("available")}>
            {results.length === 0 && <p className="text-sm text-muted">{t("noCategories")}</p>}
            <ul className="divide-y divide-line">
              {results.map((category) => (
                <li key={category.category} className="py-3">
                  <p className="text-sm font-medium">
                    {text(category.name)}{" "}
                    <span className="text-muted">· {t("free", { count: category.available })}</span>
                  </p>
                  {category.offers.length === 0 && (
                    <p className="text-sm text-muted">{t("noRates")}</p>
                  )}
                  {category.offers.map((offer) => (
                    <div
                      key={offer.rate_plan}
                      className="mt-2 flex flex-wrap items-center justify-between gap-3 text-sm"
                    >
                      <span>{text(offer.name)}</span>
                      {offer.total ? (
                        <span className="flex items-center gap-3">
                          <span className="tabular-nums">{money(offer.total, offer.currency)}</span>
                          <Button
                            variant="secondary"
                            className="min-h-8 px-3 text-xs"
                            disabled={category.available < 1}
                            onClick={() =>
                              change([
                                ...chosen,
                                {
                                  category: category.category,
                                  rate_plan: offer.rate_plan,
                                  check_in: search.check_in,
                                  check_out: search.check_out,
                                  adults: Number(search.adults),
                                  children_ages: parseAges(search.ages),
                                  services: [],
                                  name: category.name,
                                  rate: offer.name,
                                },
                              ])
                            }
                          >
                            {t("addRoom")}
                          </Button>
                        </span>
                      ) : (
                        <span className="text-muted">
                          {errors.has(offer.unavailable_code ?? "")
                            ? errors(offer.unavailable_code!)
                            : errors("generic")}
                        </span>
                      )}
                    </div>
                  ))}
                </li>
              ))}
            </ul>
          </Card>
        )}

        {chosen.length > 0 && (
          <Card title={t("rooms")}>
            <ul className="flex flex-col gap-4">
              {chosen.map((room, index) => (
                <li key={index} className="rounded-md border border-line p-3 text-sm">
                  <div className="flex flex-wrap justify-between gap-2">
                    <span>
                      <strong>{text(room.name)}</strong> · {text(room.rate)} · {day(room.check_in)} –{" "}
                      {day(room.check_out)}
                    </span>
                    <Button
                      variant="secondary"
                      className="min-h-8 px-3 text-xs"
                      onClick={() => change(chosen.filter((_, i) => i !== index))}
                    >
                      {t("remove")}
                    </Button>
                  </div>
                  {extras.length > 0 && (
                    <div className="mt-2 flex flex-wrap gap-3">
                      {extras.map((service) => (
                        <label key={service.id} className="flex items-center gap-2">
                          <input
                            type="checkbox"
                            className="size-4 accent-bronze"
                            checked={room.services.some((s) => s.service === service.id)}
                            onChange={(e) =>
                              change(
                                chosen.map((other, i) =>
                                  i !== index
                                    ? other
                                    : {
                                        ...other,
                                        services: e.target.checked
                                          ? [...other.services, { service: service.id, quantity: 1 }]
                                          : other.services.filter((s) => s.service !== service.id),
                                      },
                                ),
                              )
                            }
                          />
                          {text(service.name)}
                        </label>
                      ))}
                    </div>
                  )}
                </li>
              ))}
            </ul>
            <div className="mt-4 flex flex-wrap items-end gap-3">
              <Input
                label={t("promo")}
                value={promo}
                onChange={(e) => {
                  setPromo(e.target.value);
                  setQuote(undefined);
                }}
              />
              <Button onClick={price} disabled={busy}>
                {t("price")}
              </Button>
            </div>
          </Card>
        )}

        {quote && chosen.length > 0 && (
          <>
            <Card title={t("breakdown")}>
              <div className="flex flex-col gap-5">
                {quote.rooms.map((room, index) => (
                  <PriceLines key={index} price={room} />
                ))}
                {quote.rooms.length > 1 && (
                  <p className="flex justify-between border-t border-ink pt-2 font-semibold">
                    <span>{t("grandTotal")}</span>
                    <span>{money(quote.total, quote.currency)}</span>
                  </p>
                )}
              </div>
            </Card>
            <Card title={t("guest")}>
              <form onSubmit={submit} className="grid gap-4 sm:grid-cols-2">
                {(["full_name", "email", "phone", "nationality", "nif"] as const).map((key) => (
                  <Input
                    key={key}
                    label={f(key)}
                    type={key === "email" ? "email" : "text"}
                    required={key === "full_name"}
                    maxLength={key === "nationality" ? 2 : undefined}
                    value={guest[key]}
                    onChange={(e) => setGuest((g) => ({ ...g, [key]: e.target.value }))}
                  />
                ))}
                <Select
                  label={f("locale")}
                  value={booking.locale}
                  onChange={(e) => setBooking((b) => ({ ...b, locale: e.target.value }))}
                >
                  {routing.locales.map((code) => (
                    <option key={code} value={code}>
                      {locales(code)}
                    </option>
                  ))}
                </Select>
                <Select
                  label={f("source")}
                  value={booking.source}
                  onChange={(e) => setBooking((b) => ({ ...b, source: e.target.value }))}
                >
                  {["phone", "walk_in", "email", "website", "staff", "other"].map((code) => (
                    <option key={code} value={code}>
                      {option(code)}
                    </option>
                  ))}
                </Select>
                <Select
                  label={f("status")}
                  value={booking.status}
                  onChange={(e) => setBooking((b) => ({ ...b, status: e.target.value }))}
                >
                  {["confirmed", "awaiting_payment", "pending"].map((code) => (
                    <option key={code} value={code}>
                      {option(code)}
                    </option>
                  ))}
                </Select>
                {booking.status === "awaiting_payment" && (
                  <Input
                    label={f("payment_due_at")}
                    type="datetime-local"
                    required
                    value={booking.payment_due_at}
                    onChange={(e) => setBooking((b) => ({ ...b, payment_due_at: e.target.value }))}
                  />
                )}
                {chosen.length > 1 && (
                  <Input
                    label={f("group_name")}
                    value={booking.group_name}
                    onChange={(e) => setBooking((b) => ({ ...b, group_name: e.target.value }))}
                  />
                )}
                <div className="sm:col-span-2">
                  <Textarea
                    label={f("special_requests")}
                    value={booking.special_requests}
                    onChange={(e) => setBooking((b) => ({ ...b, special_requests: e.target.value }))}
                  />
                </div>
                <div className="flex flex-col items-start gap-3 sm:col-span-2">
                  {error && <Notice tone="error">{error}</Notice>}
                  <Button type="submit" disabled={busy}>
                    {busy ? common("saving") : t("create")}
                  </Button>
                </div>
              </form>
            </Card>
          </>
        )}
      </div>
    </>
  );
}
