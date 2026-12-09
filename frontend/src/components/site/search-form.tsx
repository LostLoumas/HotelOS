"use client";

import { useTranslations } from "next-intl";
import { useState } from "react";
import { Button, Input, Select } from "@/components/ui";
import { useRouter } from "@/i18n/navigation";
import { addDays } from "@/lib/format";
import { NightStrip } from "./night-strip";

export type Stay = {
  checkIn: string;
  checkOut: string;
  adults: number;
  children: number[];
};

export const stayQuery = (stay: Stay) =>
  new URLSearchParams({
    check_in: stay.checkIn,
    check_out: stay.checkOut,
    adults: String(stay.adults),
    children_ages: stay.children.join(","),
  }).toString();

export const defaultStay = (today: string): Stay => ({
  checkIn: addDays(today, 1),
  checkOut: addDays(today, 3),
  adults: 2,
  children: [],
});

export function StayFields({ today, value, onChange }: {
  today: string;
  value: Stay;
  onChange: (stay: Stay) => void;
}) {
  const t = useTranslations("site.search");
  const set = (patch: Partial<Stay>) => onChange({ ...value, ...patch });
  return (
    <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
      <Input
        label={t("checkIn")}
        type="date"
        required
        min={today}
        value={value.checkIn}
        onChange={(e) => {
          const checkIn = e.target.value;
          // Keep departure after arrival without making the guest fix it.
          set({
            checkIn,
            checkOut: checkIn && value.checkOut <= checkIn ? addDays(checkIn, 1) : value.checkOut,
          });
        }}
      />
      <Input
        label={t("checkOut")}
        type="date"
        required
        min={value.checkIn ? addDays(value.checkIn, 1) : today}
        value={value.checkOut}
        onChange={(e) => set({ checkOut: e.target.value })}
      />
      <Select
        label={t("adults")}
        value={value.adults}
        onChange={(e) => set({ adults: Number(e.target.value) })}
      >
        {[1, 2, 3, 4, 5, 6].map((n) => (
          <option key={n}>{n}</option>
        ))}
      </Select>
      <Select
        label={t("children")}
        value={value.children.length}
        onChange={(e) =>
          set({
            children: Array.from(
              { length: Number(e.target.value) },
              (_, i) => value.children[i] ?? 8,
            ),
          })
        }
      >
        {[0, 1, 2, 3, 4].map((n) => (
          <option key={n}>{n}</option>
        ))}
      </Select>
      {value.children.map((age, index) => (
        <Select
          key={index}
          label={t("childAge", { n: index + 1 })}
          value={age}
          onChange={(e) =>
            set({
              children: value.children.map((a, i) => (i === index ? Number(e.target.value) : a)),
            })
          }
        >
          {Array.from({ length: 18 }, (_, n) => (
            <option key={n}>{n}</option>
          ))}
        </Select>
      ))}
    </div>
  );
}

/** The booking widget on the public pages; the booking page does the searching. */
export function SearchForm({ today, open }: { today: string; open: boolean }) {
  const t = useTranslations("site.search");
  const router = useRouter();
  const [stay, setStay] = useState(() => defaultStay(today));

  if (!open)
    return <p className="rounded-xl border border-line bg-surface p-5 text-ink">{t("closed")}</p>;

  return (
    <form
      aria-label={t("legend")}
      className="flex flex-col gap-5 rounded-xl border border-line bg-surface p-5 text-ink shadow-xl shadow-ink/10 sm:p-6"
      onSubmit={(event) => {
        event.preventDefault();
        router.push(`/book?${stayQuery(stay)}`);
      }}
    >
      <div className="mx-auto w-full max-w-md">
        <NightStrip checkIn={stay.checkIn} checkOut={stay.checkOut} />
      </div>
      <StayFields today={today} value={stay} onChange={setStay} />
      <Button type="submit" className="min-h-12 text-base">
        {t("submit")}
      </Button>
    </form>
  );
}
