import type { User } from "@/lib/session";

export type ActivityEvent = {
  id: string;
  at: string;
  action: string;
  actor: User | null;
  subject_type: string | null;
  subject_id: string | null;
  data: Record<string, unknown>;
};

/** Dates as people in India read them, in their own time zone. */
export function formatWhen(iso: string, timeZone?: string): string {
  return new Intl.DateTimeFormat("en-IN", { dateStyle: "medium", timeStyle: "short", timeZone }).format(new Date(iso));
}

const ROLE: Record<string, string> = { owner: "Owner", editor: "Editor", reviewer: "Reviewer" };

/** One line per activity event, in plain words. Unknown actions fall back to their code. */
export function describeEvent(e: ActivityEvent): string {
  const d = e.data;
  const s = (k: string) => String(d[k] ?? "");
  switch (e.action) {
    case "auth.signin":
      return d.method === "link" ? "signed in with an emergency link" : "signed in with Google";
    case "auth.signout":
      return "signed out";
    case "auth.signin_refused":
      return `refused sign-in for ${s("email")} (${s("reason").replace("_", " ")})`;
    case "auth.login_link_created":
      return "created an emergency sign-in link on the host laptop";
    case "auth.login_link_used":
      return "used an emergency sign-in link";
    case "invite.created":
      return `invited ${s("email")} as ${ROLE[s("role")] ?? s("role")}`;
    case "invite.revoked":
      return `cancelled the invite to ${s("email")}`;
    case "invite.accepted":
      return "accepted their invite";
    case "user.role_changed":
      return `changed ${s("email")} from ${ROLE[s("from")] ?? s("from")} to ${ROLE[s("to")] ?? s("to")}`;
    case "user.disabled":
      return `disabled ${s("email")}`;
    case "user.enabled":
      return `re-enabled ${s("email")}`;
    case "user.sessions_revoked":
      return `signed ${s("email")} out everywhere`;
    case "user.owner_created":
      return `made ${s("email")} an Owner from the host laptop`;
    case "settings.approval_rule":
      return d.enabled ? "turned the approval rule on" : "turned the approval rule off (self-approval allowed)";
    default:
      return e.action;
  }
}
