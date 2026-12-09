"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { useMessages } from "./forms";

/** Loads data for a screen, reloads on demand and ignores answers that arrive out of order. */
export function useLoad<T>(loader: () => Promise<T>, key = "") {
  const { errorText } = useMessages();
  const [data, setData] = useState<T>();
  const [error, setError] = useState<string>();
  const latest = useRef(loader);
  const turn = useRef(0);
  useEffect(() => {
    latest.current = loader;
  });

  const reload = useCallback(async () => {
    const mine = ++turn.current;
    try {
      const result = await latest.current();
      if (mine === turn.current) {
        setData(result);
        setError(undefined);
      }
    } catch (caught) {
      if (mine === turn.current) setError(errorText(caught));
    }
  }, [errorText]);

  useEffect(() => {
    // State is set only after the request resolves.
    void reload();
  }, [reload, key]);

  return { data, error, reload };
}
