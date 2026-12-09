"use client";

import { useTranslations } from "next-intl";
import { useDisplay } from "@/lib/format";

export type Price = {
  currency: string;
  net: string;
  tax: string;
  total: string;
  deposit?: { amount: string; due_on: string | null } | null;
  unverified_tax?: boolean;
  lines: {
    type: string;
    date: string | null;
    quantity: number;
    gross: string;
    name?: unknown;
  }[];
};

/** The server's breakdown, shown as received. */
export function PriceLines({ price }: { price: Price }) {
  const t = useTranslations("price");
  const { money, day, option, text } = useDisplay();
  return (
    <div className="text-sm">
      <ul className="divide-y divide-line">
        {price.lines.map((line, index) => (
          <li key={index} className="flex justify-between gap-4 py-1.5">
            <span>
              {line.type === "service" && line.name ? text(line.name) : option(line.type)}
              {line.date && <span className="text-muted"> · {day(line.date)}</span>}
              {line.quantity > 1 && <span className="text-muted"> × {line.quantity}</span>}
            </span>
            <span className="tabular-nums">{money(line.gross, price.currency)}</span>
          </li>
        ))}
      </ul>
      <dl className="mt-2 border-t border-ink/30 pt-2 tabular-nums">
        {(
          [
            ["net", price.net],
            ["tax", price.tax],
            ["total", price.total],
          ] as const
        ).map(([key, amount]) => (
          <div key={key} className={`flex justify-between ${key === "total" ? "font-semibold" : "text-muted"}`}>
            <dt>{t(key)}</dt>
            <dd>{money(amount, price.currency)}</dd>
          </div>
        ))}
        {price.deposit && Number(price.deposit.amount) > 0 && (
          <div className="flex justify-between text-muted">
            <dt>{t("deposit")}</dt>
            <dd>{money(price.deposit.amount, price.currency)}</dd>
          </div>
        )}
      </dl>
      {price.unverified_tax && <p className="mt-2 text-xs text-danger">{t("unverified")}</p>}
    </div>
  );
}
