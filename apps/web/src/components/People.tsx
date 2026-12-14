"use client";

import { useCallback, useEffect, useState, type FormEvent } from "react";

import { useSession } from "@/components/SessionProvider";
import { formatWhen } from "@/lib/format";
import { api, ROLE_LABEL, type Role, type User } from "@/lib/session";

type Invite = { id: string; email: string; role: Role; expires_at: string; created_at: string };
type PeopleBody = { users: User[]; invites: Invite[] };

const ROLES: Role[] = ["owner", "reviewer", "editor"];

/** People (Owner only): invite by Google email, change roles, disable, sign someone out everywhere. */
export function People() {
  const { me, can } = useSession();
  const [data, setData] = useState<PeopleBody | null>(null);
  const [message, setMessage] = useState<{ kind: "ok" | "error"; text: string } | null>(null);
  const [email, setEmail] = useState("");
  const [role, setRole] = useState<Role>("reviewer");

  const load = useCallback(async () => {
    setData(await api<PeopleBody>("/api/people"));
  }, []);

  const manager = can("team.manage");
  useEffect(() => {
    if (!manager) return;
    // eslint-disable-next-line react-hooks/set-state-in-effect -- loading the list once on mount
    load().catch((e: Error) => setMessage({ kind: "error", text: e.message }));
  }, [manager, load]);

  async function act(fn: () => Promise<unknown>, ok: string) {
    setMessage(null);
    try {
      await fn();
      await load();
      setMessage({ kind: "ok", text: ok });
    } catch (e) {
      setMessage({ kind: "error", text: e instanceof Error ? e.message : "Something went wrong." });
    }
  }

  function invite(e: FormEvent) {
    e.preventDefault();
    const to = email.trim();
    void act(async () => {
      await api("/api/invites", { method: "POST", body: { email: to, role } });
      setEmail("");
    }, `Invited ${to}. They can now sign in with that Google account (invite valid 7 days).`);
  }

  if (!me) return <p className="text-zinc-400">Loading…</p>;
  if (!manager) return <p className="text-zinc-600">Only the Owner can manage people.</p>;

  return (
    <section className="max-w-3xl space-y-8">
      <div>
        <h1 className="text-2xl font-semibold">People</h1>
        <p className="text-zinc-600">Only invited Google accounts can sign in.</p>
      </div>

      {message ? (
        <p
          role={message.kind === "error" ? "alert" : "status"}
          className={`rounded p-3 text-sm ${message.kind === "error" ? "bg-red-50 text-red-800" : "bg-emerald-50 text-emerald-800"}`}
        >
          {message.text}
        </p>
      ) : null}

      <form onSubmit={invite} className="flex flex-wrap items-end gap-3" aria-label="Invite someone">
        <label className="flex flex-1 flex-col text-sm">
          Google email
          <input
            type="email"
            required
            value={email}
            onChange={(e) => setEmail(e.target.value)}
            placeholder="name@gmail.com"
            className="mt-1 rounded border border-zinc-300 px-2 py-1.5"
          />
        </label>
        <label className="flex flex-col text-sm">
          Role
          <select
            value={role}
            onChange={(e) => setRole(e.target.value as Role)}
            className="mt-1 rounded border border-zinc-300 px-2 py-1.5"
          >
            {ROLES.map((r) => (
              <option key={r} value={r}>
                {ROLE_LABEL[r]}
              </option>
            ))}
          </select>
        </label>
        <button type="submit" className="rounded bg-zinc-900 px-4 py-1.5 text-white hover:bg-zinc-700">
          Invite
        </button>
      </form>

      <table className="w-full text-left text-sm">
        <thead className="text-zinc-500">
          <tr>
            <th className="py-2">Person</th>
            <th>Role</th>
            <th>Status</th>
            <th>Last seen</th>
            <th />
          </tr>
        </thead>
        <tbody>
          {data?.users.map((u) => (
            <tr key={u.id} className="border-t border-zinc-100">
              <td className="py-2">
                <div className="font-medium">{u.name ?? u.email}</div>
                {u.name ? <div className="text-zinc-500">{u.email}</div> : null}
              </td>
              <td>
                <select
                  aria-label={`Role for ${u.email}`}
                  value={u.role}
                  onChange={(e) =>
                    act(
                      () => api(`/api/people/${u.id}`, { method: "PATCH", body: { role: e.target.value } }),
                      `${u.email} is now ${ROLE_LABEL[e.target.value as Role]}.`,
                    )
                  }
                  className="rounded border border-zinc-300 px-1 py-0.5"
                >
                  {ROLES.map((r) => (
                    <option key={r} value={r}>
                      {ROLE_LABEL[r]}
                    </option>
                  ))}
                </select>
              </td>
              <td className={u.status === "disabled" ? "text-red-700" : ""}>{u.status}</td>
              <td className="text-zinc-500">{u.last_seen_at ? formatWhen(u.last_seen_at) : "never"}</td>
              <td className="space-x-2 text-right whitespace-nowrap">
                {u.id !== me.user.id ? (
                  <>
                    <button
                      type="button"
                      className="text-zinc-600 underline"
                      onClick={() =>
                        act(
                          () => api(`/api/people/${u.id}/revoke-sessions`, { method: "POST" }),
                          `${u.email} has been signed out everywhere.`,
                        )
                      }
                    >
                      Sign out
                    </button>
                    <button
                      type="button"
                      className="text-zinc-600 underline"
                      onClick={() => {
                        const status = u.status === "disabled" ? "active" : "disabled";
                        void act(
                          () => api(`/api/people/${u.id}`, { method: "PATCH", body: { status } }),
                          `${u.email} is ${status === "disabled" ? "disabled" : "active again"}.`,
                        );
                      }}
                    >
                      {u.status === "disabled" ? "Enable" : "Disable"}
                    </button>
                  </>
                ) : (
                  <span className="text-zinc-400">you</span>
                )}
              </td>
            </tr>
          ))}
          {data?.invites.map((i) => (
            <tr key={i.id} className="border-t border-zinc-100 text-zinc-500">
              <td className="py-2">{i.email}</td>
              <td>{ROLE_LABEL[i.role]}</td>
              <td>invited</td>
              <td>expires {formatWhen(i.expires_at)}</td>
              <td className="text-right">
                <button
                  type="button"
                  className="underline"
                  onClick={() =>
                    act(() => api(`/api/invites/${i.id}`, { method: "DELETE" }), `Invite to ${i.email} cancelled.`)
                  }
                >
                  Cancel invite
                </button>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </section>
  );
}
