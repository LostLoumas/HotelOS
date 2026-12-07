import { describe, expect, it } from "vitest";
import { messagesFor, type Tree } from "../src/i18n/messages";
import en from "../src/messages/en.json";
import ptAO from "../src/messages/pt-AO.json";
import ptPT from "../src/messages/pt-PT.json";

const keys = (tree: Tree, prefix = ""): string[] =>
  Object.entries(tree).flatMap(([key, value]) =>
    typeof value === "string" ? [prefix + key] : keys(value, `${prefix}${key}.`),
  );

describe("translations", () => {
  it("has the same keys in pt-PT and English", () => {
    expect(keys(en).sort()).toEqual(keys(ptPT).sort());
  });

  it("only overrides keys that exist in pt-PT", () => {
    expect(keys(ptPT)).toEqual(expect.arrayContaining(keys(ptAO)));
  });

  it("falls back to pt-PT for pt-AO", () => {
    const merged = messagesFor("pt-AO") as { roles: Record<string, string> };
    expect(merged.roles.receptionist).toBe("Recepcionista");
    expect(merged.roles.owner).toBe("Proprietário");
  });

  it("has no empty strings", () => {
    for (const tree of [en, ptPT, ptAO] as Tree[]) {
      expect(JSON.stringify(tree)).not.toContain('""');
    }
  });
});
