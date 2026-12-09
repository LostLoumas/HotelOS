/** Text the hotel wrote, keyed by locale. pt-AO falls back to pt-PT, then to whatever exists. */
export function pick(value: unknown, locale: string): string {
  const map = (value ?? {}) as Record<string, string>;
  return (
    map[locale] ??
    (locale === "pt-AO" ? map["pt-PT"] : undefined) ??
    map["pt-PT"] ??
    Object.values(map)[0] ??
    ""
  );
}

export const nightsBetween = (from: string, to: string) =>
  Math.round((Date.parse(to) - Date.parse(from)) / 86_400_000);
