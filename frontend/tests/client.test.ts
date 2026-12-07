import { beforeAll, beforeEach, describe, expect, it, vi } from "vitest";

const calls: string[] = [];
let respond: (path: string) => number;

const fakeFetch = vi.fn(async (input: Request | string) => {
  const path = new URL(typeof input === "string" ? input : input.url, "http://web.test").pathname;
  calls.push(path.replace("/api/v1", ""));
  return new Response("{}", {
    status: respond(path),
    headers: { "Content-Type": "application/json" },
  });
});

let api: typeof import("../src/lib/api/client").api;

beforeAll(async () => {
  vi.stubGlobal("fetch", fakeFetch);
  vi.stubGlobal("window", { location: { origin: "http://web.test" } });
  vi.stubGlobal("location", { origin: "http://web.test" });
  vi.stubGlobal("document", { cookie: "csrftoken=abc" });
  vi.stubGlobal("navigator", {});
  ({ api } = await import("../src/lib/api/client"));
});

beforeEach(() => {
  calls.length = 0;
});

describe("expired access token", () => {
  it("refreshes once for parallel requests and retries them", async () => {
    let refreshed = false;
    respond = (path) => {
      if (path.endsWith("/auth/refresh")) {
        refreshed = true;
        return 200;
      }
      return refreshed ? 200 : 401;
    };
    const results = await Promise.all([api.GET("/api/v1/auth/me"), api.GET("/api/v1/hotel")]);
    expect(results.map((r) => r.response.status)).toEqual([200, 200]);
    expect(calls.filter((c) => c === "/auth/refresh")).toHaveLength(1);
  });

  it("returns the 401 when the session is over", async () => {
    respond = () => 401;
    const result = await api.GET("/api/v1/auth/me");
    expect(result.response.status).toBe(401);
    expect(calls).toEqual(["/auth/me", "/auth/refresh"]);
  });
});
