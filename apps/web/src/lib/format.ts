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
    case "channel.seeded":
      return `created the channel profile ${s("name")} from the seed file`;
    case "channel.updated":
      return `changed the channel profile (${Object.keys((d.changes as object) ?? {}).join(", ")})`;
    case "source.seeded":
      return `added ${s("count")} trend sources from the seed file`;
    case "source.created":
      return `added the trend source ${s("name")}`;
    case "source.updated":
      return `changed the trend source ${s("name")} (${Object.keys((d.changes as object) ?? {}).join(", ")})`;
    case "source.deleted":
      return `deleted the trend source ${s("name")}`;
    case "source.fetch_requested":
      return d.all ? `asked to fetch all ${s("sources")} sources now` : `asked to fetch ${s("name")} now`;
    case "settings.approval_rule":
      return d.enabled ? "turned the approval rule on" : "turned the approval rule off (self-approval allowed)";
    case "settings.monthly_cap":
      return `set the monthly AI cap to ₹${Number(d.to).toLocaleString("en-IN")}`;
    case "topic.status":
      return `moved “${s("title")}” to ${s("to")}`;
    case "topic.brief_edited":
      return `edited the brief “${String((d.brief as { title?: string } | undefined)?.title ?? "")}”`;
    case "topic.prompt_created":
      return `started “${s("title")}” from a prompt`;
    case "topic.prompt_blocked":
      return `had a prompt blocked: ${s("reason")}`;
    case "topic.generate_blocked":
      return `was stopped from generating “${s("title")}”: ${s("reason")}`;
    case "video.created":
      return `started the video “${s("title")}” (from a ${s("origin")})`;
    case "research.requested":
      return `started research #${s("number")} for “${s("video")}”`;
    case "research.ready":
      return `research #${s("number")} finished`;
    case "research.failed":
      return `research #${s("number")} failed: ${s("error")}`;
    case "research.blocked":
      return `research #${s("number")} was blocked by the safety check`;
    case "research.cancelled":
      return `stopped research #${s("number")}`;
    case "claim.added":
      return `added the claim “${s("text")}”`;
    case "claim.edited":
      return `edited the claim “${String((d.after as { text?: string } | undefined)?.text ?? "")}”`;
    case "claim.removed":
      return `removed the claim “${s("text")}”`;
    case "script.draft_requested":
      return `asked the AI to draft the script for “${s("video")}”`;
    case "script.draft_failed":
      return `the script draft for “${s("video")}” failed: ${s("error")}`;
    case "version.created":
      return `saved script v${s("number")} of “${s("video")}” (${s("change")})`;
    case "script.approved":
      return `approved script v${s("number")} of “${s("video")}”${d.self_approval ? " (self-approval)" : ""}`;
    case "script.rejected":
      return `sent script v${s("number")} of “${s("video")}” back: ${s("notes")}`;
    case "comment.added":
      return `commented on script v${s("version")}: “${s("body")}”`;
    case "comment.resolved":
      return `resolved the comment “${s("body")}”`;
    case "video.assigned":
      return d.to ? `assigned “${s("video")}” to ${s("to")}` : `unassigned “${s("video")}”`;
    case "asset.uploaded":
      return d.kind === "music"
        ? `uploaded the music ${s("file") || "(unnamed)"} (${s("seconds")} s)`
        : `uploaded the image ${s("file") || "(unnamed)"} (${s("size")})`;
    case "asset.screened":
      return `the image safety check said ${s("decision")}: ${s("reason")}`;
    case "asset.updated":
      return `changed an image's details (${Object.keys((d.changes as object) ?? {}).join(", ")})`;
    case "asset.cleared":
      return `cleared an image the safety check flagged: “${s("note")}”`;
    case "asset.rescreen_requested":
      return "asked for an image to be checked again";
    case "asset.removed":
      return `removed the image ${s("file")}`;
    case "asset.restored":
      return `restored the image ${s("file")}`;
    case "scene.picture_set":
      return `set the picture for scene ${s("scene")} of “${s("video")}” (${s("file")})`;
    case "scene.picture_cleared":
      return `took the picture off scene ${s("scene")} of “${s("video")}”`;
    case "scene.pictures_suggested":
      return `asked the AI which pictures fit “${s("video")}” (${s("suggested")} suggestions)`;
    case "audio.requested":
      return d.redo_scene
        ? `asked for scene ${s("redo_scene")} of “${s("video")}” to be voiced again`
        : `asked for a voice-over of “${s("video")}” (${s("voice")}${d.music ? ", with music" : ""})`;
    case "audio.ready":
      return `the voice-over of “${s("video")}” is ready (${s("seconds")} s, ${s("lufs")} LUFS, ₹${Number(d.cost_inr ?? 0).toFixed(2)})`;
    case "audio.failed":
      return `the voice-over of “${s("video")}” failed: ${s("error")}`;
    case "render.requested":
      return `asked for render #${s("render")} of “${s("video")}” (script v${s("version")})`;
    case "render.reused":
      return `asked to render “${s("video")}” again; nothing had changed, so render #${s("render")} was kept`;
    case "render.ready": {
      const failed = Array.isArray(d.checks_failed) ? (d.checks_failed as string[]) : [];
      return `render #${s("render")} of “${s("video")}” is ready (${s("seconds")} s, made in ${s("render_seconds")} s)${
        failed.length ? `; failed checks: ${failed.join(", ")}` : "; every check passed"
      }`;
    }
    case "render.failed":
      return `render #${s("render")} of “${s("video")}” failed: ${s("error")}`;
    default:
      return e.action;
  }
}
