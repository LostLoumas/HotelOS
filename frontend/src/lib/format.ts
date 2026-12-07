"use client";

import { useFormatter, useLocale, useTranslations } from "next-intl";
import { useCallback } from "react";

export type I18n = Record<string, string> | null | undefined;

export function useDisplay() {
  const locale = useLocale();
  const format = useFormatter();
  const options = useTranslations("opt");

  /** Hotel-entered content: pt-AO falls back to pt-PT, then to whatever exists. */
  const text = useCallback(
    (value: unknown) => {
      const map = (value ?? {}) as Record<string, string>;
      return (
        map[locale] ??
        (locale === "pt-AO" ? map["pt-PT"] : undefined) ??
        Object.values(map)[0] ??
        "—"
      );
    },
    [locale],
  );
  // Display only: amounts are always calculated by the server.
  const money = useCallback(
    (amount: string | number, currency: string) =>
      format.number(Number(amount), { style: "currency", currency }),
    [format],
  );
  const day = useCallback(
    (iso?: string | null) =>
      iso
        ? format.dateTime(new Date(`${iso}T12:00:00Z`), { dateStyle: "medium", timeZone: "UTC" })
        : "—",
    [format],
  );
  const option = useCallback(
    (value: string) => (options.has(value) ? options(value) : value),
    [options],
  );
  return { text, money, day, option };
}

export function addDays(iso: string, days: number) {
  const date = new Date(`${iso}T12:00:00Z`);
  date.setUTCDate(date.getUTCDate() + days);
  return date.toISOString().slice(0, 10);
}

export const today = () => new Date().toLocaleDateString("sv-SE");
