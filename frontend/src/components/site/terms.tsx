"use client";

import { useTranslations } from "next-intl";
import { useDisplay } from "@/lib/format";

type Tier = { days_before: number; penalty_type: "percent" | "nights" | "fixed"; value: string };

/** A rate's cancellation steps in words. */
export function CancellationTerms({ tiers, currency }: { tiers: unknown; currency: string }) {
  const t = useTranslations("site.terms");
  const { money } = useDisplay();
  const steps = [...((tiers ?? []) as Tier[])].sort((a, b) => b.days_before - a.days_before);
  if (steps.length === 0) return <p>{t("free")}</p>;
  return (
    <ul>
      <li>{t("freeUntil", { days: steps[0].days_before })}</li>
      {steps.map((step) => (
        <li key={step.days_before}>
          {step.penalty_type === "fixed"
            ? t("fixed", { days: step.days_before, amount: money(step.value, currency) })
            : t(step.penalty_type, { days: step.days_before, value: Number(step.value) })}
        </li>
      ))}
    </ul>
  );
}
