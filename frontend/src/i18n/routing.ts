import { defineRouting } from "next-intl/routing";

export const routing = defineRouting({
  locales: ["pt-PT", "pt-AO", "en"],
  defaultLocale: "pt-PT",
});

export type Locale = (typeof routing.locales)[number];
