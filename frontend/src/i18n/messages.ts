import en from "../messages/en.json";
import ptAO from "../messages/pt-AO.json";
import ptPT from "../messages/pt-PT.json";
import type { Locale } from "./routing";

export type Tree = { [key: string]: string | Tree };

export function merge(base: Tree, override: Tree): Tree {
  const result: Tree = { ...base };
  for (const [key, value] of Object.entries(override)) {
    const current = result[key];
    result[key] =
      typeof value === "object" && typeof current === "object" ? merge(current, value) : value;
  }
  return result;
}

/** pt-AO only lists where Angolan wording differs from pt-PT. */
export function messagesFor(locale: Locale): Tree {
  if (locale === "en") return en;
  return locale === "pt-AO" ? merge(ptPT, ptAO) : ptPT;
}
