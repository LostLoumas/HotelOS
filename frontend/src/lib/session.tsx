"use client";

import { createContext, useContext } from "react";
import type { Schemas } from "./api/client";

export type Me = Schemas["Me"];

type Session = { me: Me; reload: () => Promise<void> };

export const SessionContext = createContext<Session | null>(null);

export function useSession() {
  const session = useContext(SessionContext);
  if (!session) throw new Error("useSession needs the dashboard layout");
  return { ...session, can: (code: string) => session.me.permissions.includes(code) };
}
