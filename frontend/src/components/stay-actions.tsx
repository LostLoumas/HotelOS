"use client";

import { useTranslations } from "next-intl";
import { useState } from "react";
import { Button, ConfirmButton, Input, Notice } from "@/components/ui";
import { ApiError, request } from "@/lib/api/client";
import { useMessages } from "@/lib/forms";
import { useSession } from "@/lib/session";

/** Refusals a manager may deliberately override, and the flag that does it. */
const OVERRIDES: Record<string, string> = {
  room_not_ready: "accept_unready",
  balance_due: "allow_balance",
};
const small = "min-h-8 px-3 text-xs";

/** What the front desk can do with one room of a booking. The server decides what is allowed. */
export function StayActions({
  line,
  status,
  arrived,
  checkOut,
  onDone,
}: {
  line: string;
  status: string;
  /** The arrival date has been reached. */
  arrived: boolean;
  checkOut?: string;
  onDone: () => Promise<void>;
}) {
  const t = useTranslations("stay");
  const r = useTranslations("resource");
  const common = useTranslations("common");
  const { errorText } = useMessages();
  const { can } = useSession();
  const [failure, setFailure] = useState<string>();
  const [override, setOverride] = useState<{ action: string; flag: string }>();
  const [extending, setExtending] = useState(false);
  const [until, setUntil] = useState("");
  const [busy, setBusy] = useState(false);

  async function run(action: string, body: Record<string, unknown> = {}) {
    setBusy(true);
    setFailure(undefined);
    setOverride(undefined);
    try {
      await request("POST", `/reservation-rooms/${line}/${action}`, body);
      setExtending(false);
      await onDone();
    } catch (caught) {
      setFailure(errorText(caught));
      const flag = caught instanceof ApiError ? OVERRIDES[caught.problem.code] : undefined;
      if (flag && can("reservations.override")) setOverride({ action, flag });
    }
    setBusy(false);
  }

  const desk = can("frontdesk.operate");
  return (
    <div className="flex flex-col items-start gap-2">
      <div className="flex flex-wrap gap-2">
        {desk && status === "confirmed" && arrived && (
          <>
            <Button className={small} disabled={busy} onClick={() => void run("check-in")}>
              {t("checkIn")}
            </Button>
            <ConfirmButton
              label={t("noShow")}
              confirm={r("confirm")}
              onConfirm={() => void run("no-show")}
            />
            {can("reservations.override") && (
              <ConfirmButton
                label={t("noShowWaived")}
                confirm={r("confirm")}
                onConfirm={() => void run("no-show", { waive_penalty: true })}
              />
            )}
          </>
        )}
        {desk && status === "checked_in" && (
          <Button className={small} disabled={busy} onClick={() => void run("check-out")}>
            {t("checkOut")}
          </Button>
        )}
        {can("reservations.modify") && status === "checked_in" && checkOut && !extending && (
          <Button variant="secondary" className={small} onClick={() => setExtending(true)}>
            {t("extend")}
          </Button>
        )}
      </div>
      {extending && (
        <form
          className="flex flex-wrap items-end gap-2"
          onSubmit={(event) => {
            event.preventDefault();
            void run("extend", { check_out: until });
          }}
        >
          <Input
            label={t("until")}
            type="date"
            required
            min={checkOut}
            value={until}
            onChange={(event) => setUntil(event.target.value)}
          />
          <Button type="submit" disabled={busy}>
            {t("extend")}
          </Button>
          <Button variant="secondary" onClick={() => setExtending(false)}>
            {common("cancel")}
          </Button>
        </form>
      )}
      {failure && <Notice tone="error">{failure}</Notice>}
      {override && (
        <Button
          variant="danger"
          className={small}
          onClick={() => void run(override.action, { [override.flag]: true })}
        >
          {t("anyway")}
        </Button>
      )}
    </div>
  );
}
