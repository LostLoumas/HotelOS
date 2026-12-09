"use client";

import { useFormatter } from "next-intl";
import { useCallback } from "react";

/** Numbers with their names, read as a list rather than as decoration. */
export function Figures({ items }: { items: [string, React.ReactNode][] }) {
  return (
    <dl className="grid grid-cols-2 gap-x-4 gap-y-5 sm:grid-cols-4">
      {items.map(([label, value]) => (
        <div key={label}>
          <dt className="text-xs text-muted">{label}</dt>
          <dd className="text-lg font-medium tabular-nums">{value}</dd>
        </div>
      ))}
    </dl>
  );
}

export function usePercent() {
  const format = useFormatter();
  /** The server sends "25.0", or nothing when there is nothing to divide by. */
  return useCallback(
    (value: string | null | undefined) =>
      value == null
        ? "—"
        : format.number(Number(value) / 100, { style: "percent", maximumFractionDigits: 1 }),
    [format],
  );
}
