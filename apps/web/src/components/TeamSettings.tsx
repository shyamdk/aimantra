"use client";

import { useEffect, useState } from "react";

import { useSession } from "@/components/SessionProvider";
import { api } from "@/lib/session";
import { capUsed, formatInr, type Spend } from "@/lib/topics";

type Settings = { approval_rule_enabled: boolean; monthly_cap_inr: number };

/** Team rules: the approval rule (F1) and the monthly AI spending cap (F4). Everyone can see them;
 * only the Owner can change them. */
export function TeamSettings() {
  const { can } = useSession();
  const [settings, setSettings] = useState<Settings | null>(null);
  const [spend, setSpend] = useState<Spend | null>(null);
  const [cap, setCap] = useState("");
  const [error, setError] = useState<string | null>(null);
  const editable = can("settings.manage");

  useEffect(() => {
    api<Settings>("/api/team-settings")
      .then((s) => {
        setSettings(s);
        setCap(String(s.monthly_cap_inr));
      })
      .catch((e: Error) => setError(e.message));
    api<Spend>("/api/spend")
      .then(setSpend)
      .catch(() => setSpend(null));
  }, []);

  async function save(body: Partial<Settings>) {
    setError(null);
    try {
      const s = await api<Settings>("/api/team-settings", { method: "PATCH", body });
      setSettings(s);
      setCap(String(s.monthly_cap_inr));
      setSpend(await api<Spend>("/api/spend"));
    } catch (e) {
      setError(e instanceof Error ? e.message : "Couldn't save.");
    }
  }

  return (
    <section className="max-w-2xl space-y-3" aria-labelledby="team-heading">
      <h2 id="team-heading" className="text-lg font-semibold">
        Team
      </h2>
      {error ? (
        <p role="alert" className="text-sm text-red-700">
          {error}
        </p>
      ) : null}
      {settings ? (
        <label className="flex items-start gap-3">
          <input
            type="checkbox"
            className="mt-1"
            checked={settings.approval_rule_enabled}
            disabled={!editable}
            onChange={(e) => save({ approval_rule_enabled: e.target.checked })}
          />
          <span>
            <span className="font-medium">Approval rule</span>
            <span className="block text-sm text-zinc-600">
              The person approving a script or video must not be its author. Turn off only on days when one person works
              alone; every self-approval is then marked in the activity log.
              {editable ? null : " Only the Owner can change this."}
            </span>
          </span>
        </label>
      ) : null}
      {settings ? (
        <form
          className="space-y-1"
          onSubmit={(e) => {
            e.preventDefault();
            save({ monthly_cap_inr: Number(cap) });
          }}
        >
          <label className="block font-medium" htmlFor="monthly-cap">
            Monthly AI spending cap
          </label>
          <p className="text-sm text-zinc-600">
            Paid AI calls stop for the rest of the calendar month (India time) once this month&apos;s spend reaches the
            cap. Safety checks that can&apos;t run then send topics to a person instead of passing them.
          </p>
          <div className="flex items-center gap-2">
            <span>₹</span>
            <input
              id="monthly-cap"
              type="number"
              min={0}
              max={1000000}
              step={100}
              required
              disabled={!editable}
              value={cap}
              onChange={(e) => setCap(e.target.value)}
              className="w-32 rounded border border-zinc-300 px-2 py-1"
            />
            {editable ? (
              <button type="submit" className="rounded bg-zinc-900 px-3 py-1 text-sm text-white">
                Save cap
              </button>
            ) : (
              <span className="text-sm text-zinc-500">Only the Owner can change this.</span>
            )}
          </div>
          {spend ? (
            <p className="text-sm text-zinc-700">
              Spent this month: {formatInr(spend.month_spend_inr)} of {formatInr(spend.monthly_cap_inr, false)} (
              {capUsed(spend)}%).
            </p>
          ) : null}
        </form>
      ) : null}
    </section>
  );
}
