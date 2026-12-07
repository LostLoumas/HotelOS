"use client";

import { useTranslations } from "next-intl";
import { useCallback } from "react";
import type { FieldPath, FieldValues, UseFormSetError } from "react-hook-form";
import { ApiError } from "./api/client";

export function useMessages() {
  const errors = useTranslations("errors");
  const fields = useTranslations("fields");

  const errorText = useCallback(
    (error: unknown) => {
      const code = error instanceof ApiError ? error.problem.code : "generic";
      return errors(errors.has(code) ? code : "generic");
    },
    [errors],
  );

  const fieldText = useCallback(
    (code?: string) => (code ? fields(fields.has(code) ? code : "invalid") : undefined),
    [fields],
  );

  return { errorText, fieldText };
}

/** Attach server-side field errors to the matching form fields. */
export function applyServerErrors<T extends FieldValues>(
  error: unknown,
  setError: UseFormSetError<T>,
) {
  if (!(error instanceof ApiError)) return;
  for (const [field, codes] of Object.entries(error.problem.errors ?? {})) {
    setError(field as FieldPath<T>, { message: codes[0] });
  }
}
