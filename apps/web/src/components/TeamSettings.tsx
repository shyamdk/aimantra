"use client";

import { useEffect, useState } from "react";

import { useSession } from "@/components/SessionProvider";
import { api } from "@/lib/session";

type Settings = { approval_rule_enabled: boolean };

/** Team rules (F1): the approval rule. Everyone can see it; only the Owner can change it. */
export function TeamSettings() {
  const { can } = useSession();
  const [settings, setSettings] = useState<Settings | null>(null);
  const [error, setError] = useState<string | null>(null);
  const editable = can("settings.manage");

  useEffect(() => {
    api<Settings>("/api/team-settings")
      .then(setSettings)
      .catch((e: Error) => setError(e.message));
  }, []);

  async function toggle(enabled: boolean) {
    setError(null);
    try {
      setSettings(
        await api<Settings>("/api/team-settings", { method: "PATCH", body: { approval_rule_enabled: enabled } }),
      );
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
            onChange={(e) => toggle(e.target.checked)}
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
    </section>
  );
}
