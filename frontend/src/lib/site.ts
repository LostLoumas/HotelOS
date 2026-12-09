import "server-only";
import { cache } from "react";
import type { Schemas } from "./api/client";

const backend = process.env.BACKEND_URL ?? "http://127.0.0.1:8000";

/** Public content, read on every request so that edits in the dashboard show at once. */
async function read<T>(path: string): Promise<T | null> {
  // Server to server inside the private network: tell Django not to redirect to HTTPS.
  const response = await fetch(`${backend}/api/v1/public/${path}`, {
    cache: "no-store",
    headers: { "X-Forwarded-Proto": "https" },
  });
  if (response.status === 404) return null;
  if (!response.ok) throw new Error(`public/${path}: ${response.status}`);
  return (await response.json()) as T;
}

export const getSite = cache(() => read<Schemas["PublicSite"]>("site"));
export const getRooms = cache(
  async () => (await read<Schemas["PublicCategory"][]>("room-categories")) ?? [],
);
export const getRoom = cache((slug: string) =>
  read<Schemas["PublicCategoryDetail"]>(`room-categories/${encodeURIComponent(slug)}`),
);
export const getServices = cache(
  async () => (await read<Schemas["PublicService"][]>("services")) ?? [],
);
