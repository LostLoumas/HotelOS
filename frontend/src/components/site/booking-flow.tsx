"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { motion, useReducedMotion } from "motion/react";
import { useLocale, useTranslations } from "next-intl";
import { useCallback, useEffect, useRef, useState } from "react";
import { useForm } from "react-hook-form";
import { z } from "zod";
import { PriceLines, type Price } from "@/components/price-lines";
import { Button, Checkbox, Input, Notice, Select, Textarea } from "@/components/ui";
import { Link } from "@/i18n/navigation";
import { ApiError, request, type Schemas } from "@/lib/api/client";
import { nightsBetween, pick } from "@/lib/content";
import { useMessages } from "@/lib/forms";
import { useDisplay } from "@/lib/format";
import { randomKey } from "@/lib/random";
import { useLoad } from "@/lib/use-load";
import { NightStrip } from "./night-strip";
import { PayPanel } from "./pay-panel";
import { defaultStay, StayFields, stayQuery, type Stay } from "./search-form";
import { CancellationTerms } from "./terms";

const STEPS = ["search", "rooms", "details", "extras", "review"] as const;
const MAX_ROOMS = 5;
const STORE = "hotelos.booking";

const guestSchema = z.object({
  full_name: z.string().trim().min(1, "required"),
  email: z.email("email"),
  phone: z.string().trim().min(1, "required"),
  residence_country: z.string().trim().regex(/^([A-Za-z]{2})?$/, "invalid"),
  nif: z.string().trim().max(20, "invalid"),
  special_requests: z.string().max(2000, "invalid"),
});
type Guest = z.infer<typeof guestSchema>;

type Choice = { category: string; rate_plan: string; quantity: number };
type State = {
  step: (typeof STEPS)[number];
  stay: Stay;
  cart: Choice[];
  hold?: { token: string; expires_at: string };
  guest: Guest;
  extras: Record<string, number>;
  promo: string;
};
type Service = Schemas["PublicService"];

const EMPTY_GUEST: Guest = {
  full_name: "",
  email: "",
  phone: "",
  residence_country: "",
  nif: "",
  special_requests: "",
};

const releaseHold = (token: string) =>
  request("DELETE", `/public/holds/${token}`).catch(() => undefined);

/** One entry per room. Per-person extras go on every room; the rest on the first. */
function roomRequests(state: State, services: Service[]) {
  const { stay } = state;
  return state.cart
    .flatMap((choice) => Array.from({ length: choice.quantity }, () => choice))
    .map((choice, index) => ({
      category: choice.category,
      rate_plan: choice.rate_plan,
      check_in: stay.checkIn,
      check_out: stay.checkOut,
      adults: stay.adults,
      children_ages: stay.children,
      services: services
        .filter(
          (s) => state.extras[s.id] && (s.price_basis.startsWith("per_person") || index === 0),
        )
        .map((s) => ({ service: s.id, quantity: state.extras[s.id] })),
    }));
}

function initialState(today: string, query: string): State {
  const params = new URLSearchParams(query);
  const checkIn = params.get("check_in");
  const checkOut = params.get("check_out");
  const asked: Stay | undefined =
    checkIn && checkOut && checkIn >= today && checkOut > checkIn
      ? {
          checkIn,
          checkOut,
          adults: Number(params.get("adults")) || 2,
          children: (params.get("children_ages") ?? "").split(",").filter(Boolean).map(Number),
        }
      : undefined;
  let saved: State | undefined;
  try {
    saved = JSON.parse(sessionStorage.getItem(STORE) ?? "null") ?? undefined;
  } catch {
    saved = undefined;
  }
  // Resume where the guest was, unless they have since searched for something else.
  if (saved && saved.stay.checkIn >= today && (!asked || stayQuery(asked) === stayQuery(saved.stay))) {
    if (saved.hold && new Date(saved.hold.expires_at) <= new Date()) {
      return { ...saved, hold: undefined, step: "rooms" };
    }
    return saved;
  }
  if (saved?.hold) void releaseHold(saved.hold.token);
  return {
    step: asked ? "rooms" : "search",
    stay: asked ?? defaultStay(today),
    cart: [],
    guest: saved?.guest ?? EMPTY_GUEST,
    extras: {},
    promo: "",
  };
}

export function BookingFlow({ today, services }: { today: string; services: Service[] }) {
  const t = useTranslations("site.flow");
  const common = useTranslations("common");
  const locale = useLocale();
  const { errorText } = useMessages();
  const [state, setState] = useState<State>();
  const [done, setDone] = useState<Schemas["CreatedBooking"]>();
  const [failure, setFailure] = useState<string>();
  const [busy, setBusy] = useState(false);
  const still = useReducedMotion();
  const heading = useRef<HTMLHeadingElement>(null);

  useEffect(() => {
    // The saved booking lives in the browser, so it can only be read after the first render.
    // eslint-disable-next-line react-hooks/set-state-in-effect
    setState((current) => current ?? initialState(today, window.location.search));
  }, [today]);

  useEffect(() => {
    if (state && !done) sessionStorage.setItem(STORE, JSON.stringify(state));
  }, [state, done]);

  const step = done ? "done" : state?.step;
  const previous = useRef<string>(undefined);
  useEffect(() => {
    if (previous.current && previous.current !== step) {
      window.scrollTo({ top: 0 });
      heading.current?.focus({ preventScroll: true });
    }
    previous.current = step;
  }, [step]);

  const patch = useCallback(
    (change: Partial<State>) => setState((current) => current && { ...current, ...change }),
    [],
  );

  if (done) return <Done booking={done} headingRef={heading} />;
  if (!state) return <p className="text-muted">{common("loading")}</p>;

  const go = (next: State["step"]) => {
    setFailure(undefined);
    patch({ step: next });
  };

  /** Dates or rooms are about to change, so what was held is given back. */
  async function unhold(next: State["step"]) {
    if (state?.hold) await releaseHold(state.hold.token);
    patch({ hold: undefined });
    go(next);
  }

  async function holdRooms(current: State) {
    setBusy(true);
    setFailure(undefined);
    try {
      const quote = await request<Schemas["PublicQuote"]>("POST", "/public/quotes", {
        rooms: roomRequests({ ...current, extras: {} }, services),
      });
      const hold = await request<Schemas["Hold"]>("POST", "/public/holds", { quote: quote.id });
      patch({ hold, step: "details" });
    } catch (error) {
      setFailure(errorText(error));
    }
    setBusy(false);
  }

  const reached = STEPS.indexOf(state.step);

  return (
    <div className="flex flex-col gap-6">
      <ol className="flex gap-2 text-xs">
        {STEPS.map((name, index) => (
          <li
            key={name}
            aria-current={name === state.step ? "step" : undefined}
            className={`flex-1 border-t-2 pt-2 ${index <= reached ? "border-bronze" : "border-line text-muted"}`}
          >
            {t(`steps.${name}`)}
          </li>
        ))}
      </ol>
      {state.hold && (
        <p className="text-sm text-muted">
          {t("held", {
            time: new Date(state.hold.expires_at).toLocaleTimeString(locale, {
              hour: "2-digit",
              minute: "2-digit",
            }),
          })}
        </p>
      )}
      {state.step !== "search" && (
        <div className="max-w-md">
          <NightStrip checkIn={state.stay.checkIn} checkOut={state.stay.checkOut} />
        </div>
      )}
      <h1 ref={heading} tabIndex={-1} className="text-4xl outline-none">
        {state.step === "rooms" ? t("choose") : t("title")}
      </h1>
      {failure && <Notice tone="error">{failure}</Notice>}

      <motion.div
        key={state.step}
        initial={still ? false : { opacity: 0, y: 8 }}
        animate={{ opacity: 1, y: 0 }}
        transition={{ duration: 0.25 }}
      >
        {state.step === "search" && (
          <form
            className="flex flex-col gap-5"
            onSubmit={(event) => {
              event.preventDefault();
              patch({ cart: [] });
              window.history.replaceState(null, "", `?${stayQuery(state.stay)}`);
              go("rooms");
            }}
          >
            <StayFields today={today} value={state.stay} onChange={(stay) => patch({ stay })} />
            <Button type="submit" className="self-start">
              {common("continue")}
            </Button>
          </form>
        )}
        {state.step === "rooms" && (
          <Rooms
            stay={state.stay}
            cart={state.cart}
            busy={busy}
            onCart={(cart) => patch({ cart })}
            onBack={() => void unhold("search")}
            onContinue={() => void holdRooms(state)}
          />
        )}
        {state.step === "details" && (
          <Details
            guest={state.guest}
            onBack={(guest) => {
              patch({ guest });
              void unhold("rooms");
            }}
            onContinue={(guest) => patch({ guest, step: "extras" })}
          />
        )}
        {state.step === "extras" && (
          <Extras
            services={services}
            chosen={state.extras}
            onChange={(extras) => patch({ extras })}
            onBack={() => go("details")}
            onContinue={() => go("review")}
          />
        )}
        {state.step === "review" && (
          <Review
            state={state}
            services={services}
            onPromo={(promo) => patch({ promo })}
            onBack={() => go("extras")}
            onLost={(message) => {
              patch({ hold: undefined, step: "rooms" });
              setFailure(message);
            }}
            onDone={(booking) => {
              sessionStorage.removeItem(STORE);
              setDone(booking);
            }}
          />
        )}
      </motion.div>
    </div>
  );
}

function Actions({ onBack, children }: { onBack: () => void; children: React.ReactNode }) {
  const common = useTranslations("common");
  return (
    <div className="flex flex-wrap items-center justify-between gap-3">
      <Button variant="secondary" onClick={onBack}>
        {common("back")}
      </Button>
      {children}
    </div>
  );
}

function Rooms({
  stay,
  cart,
  busy,
  onCart,
  onBack,
  onContinue,
}: {
  stay: Stay;
  cart: Choice[];
  busy: boolean;
  onCart: (cart: Choice[]) => void;
  onBack: () => void;
  onContinue: () => void;
}) {
  const t = useTranslations("site.flow");
  const common = useTranslations("common");
  const errors = useTranslations("errors");
  const locale = useLocale();
  const { money } = useDisplay();
  const query = stayQuery(stay);
  const { data, error } = useLoad(
    () => request<Schemas["PublicAvailability"][]>("GET", `/public/availability?${query}`),
    query,
  );
  const nights = nightsBetween(stay.checkIn, stay.checkOut);
  const total = cart.reduce((sum, choice) => sum + choice.quantity, 0);
  const anything = data?.some((c) => !c.unavailable_code);

  const quantity = (category: string, plan: string) =>
    cart.find((c) => c.category === category && c.rate_plan === plan)?.quantity ?? 0;
  const set = (category: string, rate_plan: string, value: number) =>
    onCart([
      ...cart.filter((c) => !(c.category === category && c.rate_plan === rate_plan)),
      ...(value ? [{ category, rate_plan, quantity: value }] : []),
    ]);

  return (
    <div className="flex flex-col gap-6">
      <p className="text-sm text-muted">{t("perSearch")}</p>
      {error && <Notice tone="error">{error}</Notice>}
      {!data && !error && <p className="text-muted">{common("loading")}</p>}
      {data && !anything && <Notice>{t("nothing")}</Notice>}
      {data?.map((category) => {
        const taken = cart
          .filter((c) => c.category === category.category)
          .reduce((sum, c) => sum + c.quantity, 0);
        return (
          <article
            key={category.category}
            className="grid gap-4 rounded-xl border border-line bg-surface p-4 sm:grid-cols-[12rem_1fr]"
          >
            {category.photo ? (
              // eslint-disable-next-line @next/next/no-img-element
              <img src={category.photo} alt="" className="aspect-[3/2] w-full rounded-lg object-cover" />
            ) : (
              <div className="aspect-[3/2] w-full rounded-lg bg-bronze-soft" />
            )}
            <div>
              <div className="flex flex-wrap items-baseline justify-between gap-2">
                <h2 className="text-2xl">{pick(category.name, locale)}</h2>
                {!category.unavailable_code && category.left < MAX_ROOMS && (
                  <span className="text-sm text-bronze">{t("left", { count: category.left })}</span>
                )}
              </div>
              {category.unavailable_code ? (
                <p className="mt-2 text-sm text-muted">
                  {errors(
                    errors.has(category.unavailable_code) ? category.unavailable_code : "generic",
                  )}
                </p>
              ) : (
                <ul className="mt-2 divide-y divide-line">
                  {category.offers.map((offer) => {
                    const mine = quantity(category.category, offer.rate_plan);
                    const most = Math.min(category.left - taken + mine, MAX_ROOMS - total + mine);
                    return (
                      <li key={offer.rate_plan} className="flex items-end justify-between gap-4 py-3">
                        <div className="text-sm">
                          <p className="font-medium">{pick(offer.name, locale)}</p>
                          <p className="text-lg tabular-nums">
                            {t("perRoom", {
                              price: money(offer.total, offer.currency),
                              count: nights,
                            })}
                          </p>
                          <div className="text-muted">
                            <CancellationTerms
                              tiers={offer.cancellation_tiers}
                              currency={offer.currency}
                            />
                            {Number(offer.deposit) > 0 && (
                              <p>{t("deposit", { amount: money(offer.deposit, offer.currency) })}</p>
                            )}
                          </div>
                        </div>
                        <div className="w-24 shrink-0">
                          <Select
                            label={t("quantity")}
                            value={mine}
                            onChange={(e) =>
                              set(category.category, offer.rate_plan, Number(e.target.value))
                            }
                          >
                            {Array.from({ length: Math.max(most, 0) + 1 }, (_, n) => (
                              <option key={n}>{n}</option>
                            ))}
                          </Select>
                        </div>
                      </li>
                    );
                  })}
                </ul>
              )}
            </div>
          </article>
        );
      })}
      <Actions onBack={onBack}>
        <Button disabled={busy || total === 0} onClick={onContinue}>
          {busy ? common("loading") : common("continue")}
        </Button>
      </Actions>
    </div>
  );
}

function Details({
  guest,
  onBack,
  onContinue,
}: {
  guest: Guest;
  onBack: (guest: Guest) => void;
  onContinue: (guest: Guest) => void;
}) {
  const t = useTranslations("site.flow");
  const common = useTranslations("common");
  const { fieldText } = useMessages();
  const {
    register,
    handleSubmit,
    getValues,
    formState: { errors },
  } = useForm<Guest>({ resolver: zodResolver(guestSchema), defaultValues: guest });
  const field = (name: keyof Guest) => ({
    ...register(name),
    error: fieldText(errors[name]?.message),
  });

  return (
    <form noValidate onSubmit={handleSubmit(onContinue)} className="flex flex-col gap-4">
      <div className="grid gap-4 sm:grid-cols-2">
        <Input label={t("name")} autoComplete="name" {...field("full_name")} />
        <Input label={t("email")} type="email" autoComplete="email" {...field("email")} />
        <Input label={t("phone")} type="tel" autoComplete="tel" {...field("phone")} />
        <Input
          label={t("residence")}
          autoComplete="country"
          maxLength={2}
          {...field("residence_country")}
        />
        <Input label={t("nif")} {...field("nif")} />
      </div>
      <Textarea label={t("requests")} hint={t("requestsHint")} {...field("special_requests")} />
      <Actions onBack={() => onBack(getValues())}>
        <Button type="submit">{common("continue")}</Button>
      </Actions>
    </form>
  );
}

function Extras({
  services,
  chosen,
  onChange,
  onBack,
  onContinue,
}: {
  services: Service[];
  chosen: Record<string, number>;
  onChange: (extras: Record<string, number>) => void;
  onBack: () => void;
  onContinue: () => void;
}) {
  const t = useTranslations("site.flow");
  const common = useTranslations("common");
  const locale = useLocale();
  const { money, option } = useDisplay();
  const set = (id: string, quantity: number) => {
    const next = { ...chosen, [id]: quantity };
    if (!quantity) delete next[id];
    onChange(next);
  };
  return (
    <div className="flex flex-col gap-4">
      {services.length === 0 && <p className="text-muted">{t("noExtras")}</p>}
      <ul className="divide-y divide-line">
        {services.map((service) => {
          const label = `${pick(service.name, locale)} · ${money(service.price, service.currency)} · ${option(service.price_basis).toLowerCase()}`;
          return (
            <li key={service.id} className="flex items-center justify-between gap-4 py-3">
              {service.price_basis.startsWith("per_person") ? (
                <Checkbox
                  label={label}
                  checked={Boolean(chosen[service.id])}
                  onChange={(e) => set(service.id, e.target.checked ? 1 : 0)}
                />
              ) : (
                <>
                  <span className="text-sm">{label}</span>
                  <div className="w-24 shrink-0">
                    <Select
                      label={t("units")}
                      value={chosen[service.id] ?? 0}
                      onChange={(e) => set(service.id, Number(e.target.value))}
                    >
                      {[0, 1, 2, 3, 4, 5].map((n) => (
                        <option key={n}>{n}</option>
                      ))}
                    </Select>
                  </div>
                </>
              )}
            </li>
          );
        })}
      </ul>
      <Actions onBack={onBack}>
        <Button onClick={onContinue}>{common("continue")}</Button>
      </Actions>
    </div>
  );
}

function Review({
  state,
  services,
  onPromo,
  onBack,
  onLost,
  onDone,
}: {
  state: State;
  services: Service[];
  onPromo: (promo: string) => void;
  onBack: () => void;
  onLost: (message: string) => void;
  onDone: (booking: Schemas["CreatedBooking"]) => void;
}) {
  const t = useTranslations("site.flow");
  const footer = useTranslations("site.footer");
  const common = useTranslations("common");
  const price = useTranslations("price");
  const locale = useLocale();
  const { errorText } = useMessages();
  const { money } = useDisplay();
  const [quote, setQuote] = useState<Schemas["PublicQuote"]>();
  const [failure, setFailure] = useState<string>();
  const [code, setCode] = useState(state.promo);
  const [method, setMethod] = useState("");
  const [accepted, setAccepted] = useState(false);
  const [busy, setBusy] = useState(false);
  const attempt = useRef<{ body: string; key: string }>(undefined);

  async function reprice(promo: string) {
    try {
      const result = await request<Schemas["PublicQuote"]>("POST", "/public/quotes", {
        rooms: roomRequests(state, services),
        promo_code: promo,
      });
      setQuote(result);
      setFailure(undefined);
      setMethod((m) => (result.payment_methods.includes(m) ? m : (result.payment_methods[0] ?? "")));
      onPromo(promo);
    } catch (error) {
      // A refused code must not stand in the way of a price.
      if (promo && error instanceof ApiError && error.problem.code === "promotion_invalid") {
        onPromo("");
        if (!quote) await reprice("");
      }
      setFailure(errorText(error));
    }
  }

  const asked = useRef(false);
  useEffect(() => {
    if (asked.current) return;
    asked.current = true;
    void reprice(state.promo);
  });

  async function confirm() {
    if (!quote || !state.hold) return;
    setBusy(true);
    setFailure(undefined);
    const { special_requests, ...guest } = state.guest;
    const body = {
      hold: state.hold.token,
      quote: quote.id,
      guest: { ...guest, residence_country: guest.residence_country.toUpperCase() },
      special_requests,
      payment_method: method,
      locale,
      accept_terms: accepted,
    };
    // The same request repeated (a lost answer, a double tap) must not book twice.
    const text = JSON.stringify(body);
    if (attempt.current?.body !== text) attempt.current = { body: text, key: randomKey() };
    try {
      onDone(
        await request<Schemas["CreatedBooking"]>("POST", "/public/bookings", body, {
          "Idempotency-Key": attempt.current.key,
        }),
      );
    } catch (error) {
      const problem = error instanceof ApiError ? error.problem.code : "";
      if (problem === "hold_expired" || problem === "no_availability") {
        onLost(errorText(error));
        return;
      }
      if (problem === "price_changed" || problem === "quote_expired") await reprice(state.promo);
      setFailure(errorText(error));
    }
    setBusy(false);
  }

  const rooms = (quote?.rooms ?? []) as Price[];
  return (
    <div className="flex flex-col gap-6">
      {failure && <Notice tone="error">{failure}</Notice>}
      {!quote && !failure && <p className="text-muted">{common("loading")}</p>}
      {quote && (
        <>
          <section className="flex flex-col gap-4 rounded-xl border border-line bg-surface p-5">
            {rooms.map((room, index) => (
              <div key={index}>
                {rooms.length > 1 && <h2 className="text-lg">{t("room", { n: index + 1 })}</h2>}
                <PriceLines price={{ ...room, deposit: null }} />
              </div>
            ))}
            {rooms.length > 1 && (
              <p className="flex justify-between border-t border-ink pt-3 text-lg font-semibold">
                <span>{price("total")}</span>
                <span className="tabular-nums">{money(quote.total, quote.currency)}</span>
              </p>
            )}
            {Number(quote.deposit) > 0 && (
              <p className="flex justify-between text-sm">
                <span>{price("deposit")}</span>
                <span className="tabular-nums">{money(quote.deposit, quote.currency)}</span>
              </p>
            )}
          </section>
          <form
            className="flex items-end gap-2"
            onSubmit={(event) => {
              event.preventDefault();
              void reprice(code.trim());
            }}
          >
            <Input label={t("promo")} value={code} onChange={(e) => setCode(e.target.value)} />
            <Button type="submit" variant="secondary">
              {t("apply")}
            </Button>
          </form>
          {quote.payment_methods.length === 0 ? (
            <Notice>{t("noMethod")}</Notice>
          ) : (
            <fieldset className="flex flex-col gap-2">
              <legend className="mb-2 font-display text-2xl">{t("pay")}</legend>
              {quote.payment_methods.map((value) => (
                <label
                  key={value}
                  className="flex min-h-12 items-center gap-3 rounded-lg border border-line bg-surface px-4 has-checked:border-bronze"
                >
                  <input
                    type="radio"
                    name="method"
                    className="accent-bronze"
                    checked={method === value}
                    onChange={() => setMethod(value)}
                  />
                  {t(value as "at_hotel")}
                </label>
              ))}
              {method === "bank_transfer" && <p className="text-sm text-muted">{t("bankHint")}</p>}
              {method && method !== "bank_transfer" && method !== "at_hotel" && (
                <p className="text-sm text-muted">{t("onlineHint")}</p>
              )}
            </fieldset>
          )}
          <div>
            <Checkbox
              label={t("accept")}
              checked={accepted}
              onChange={(e) => setAccepted(e.target.checked)}
            />
            <p className="flex gap-4 text-sm underline">
              <Link href="/terms" target="_blank">
                {footer("terms")}
              </Link>
              <Link href="/privacy" target="_blank">
                {footer("privacy")}
              </Link>
            </p>
          </div>
        </>
      )}
      <Actions onBack={onBack}>
        <Button
          className="min-h-12 px-8 text-base"
          disabled={busy || !quote || !method || !accepted}
          onClick={confirm}
        >
          {busy ? t("confirming") : t("confirm")}
        </Button>
      </Actions>
    </div>
  );
}

function Done({
  booking,
  headingRef,
}: {
  booking: Schemas["CreatedBooking"];
  headingRef: React.Ref<HTMLHeadingElement>;
}) {
  const t = useTranslations("site.done");
  const { money, day } = useDisplay();
  const stay = (booking.rooms as unknown as { check_in: string; check_out: string }[])[0];
  return (
    <div className="flex flex-col items-start gap-5">
      <h1 ref={headingRef} tabIndex={-1} className="text-5xl outline-none">
        {t(booking.status === "confirmed" ? "confirmed" : "awaiting_payment")}
      </h1>
      <div>
        <p className="text-sm text-muted">{t("reference")}</p>
        <p className="font-display text-4xl tracking-wide">{booking.reference}</p>
      </div>
      <div className="w-full max-w-md">
        <NightStrip checkIn={stay.check_in} checkOut={stay.check_out} />
      </div>
      {Number(booking.due_now) > 0 && booking.pay_methods.length > 0 && (
        <PayPanel
          reference={booking.reference}
          token={booking.token}
          amount={booking.due_now}
          currency={booking.currency}
          // The way of paying they picked comes first.
          methods={[...booking.pay_methods].sort(
            (a, b) => Number(b === booking.payment_method) - Number(a === booking.payment_method),
          )}
        />
      )}
      <p>{t("email", { email: booking.email })}</p>
      {booking.bank_details && booking.payment_due_at && (
        <Notice>
          <p>
            {t("transfer", {
              amount: money(
                Number(booking.deposit) > 0 ? booking.deposit : booking.total,
                booking.currency,
              ),
              date: day(booking.payment_due_at.slice(0, 10)),
            })}
          </p>
          <p className="mt-2 font-medium whitespace-pre-line">{booking.bank_details}</p>
        </Notice>
      )}
      <Link href={`/booking/manage#token=${booking.token}`} className="underline">
        {t("manage")}
      </Link>
      <button type="button" className="underline" onClick={() => window.location.assign(window.location.pathname)}>
        {t("again")}
      </button>
    </div>
  );
}
