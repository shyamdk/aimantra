"use client";

import { useEffect, useState } from "react";

import { failedChecks, healthState, type HealthState, type ReadyBody } from "@/lib/health";

const STYLE: Record<HealthState, { dot: string; label: string }> = {
  ok: { dot: "bg-emerald-500", label: "All systems ready" },
  degraded: { dot: "bg-amber-500", label: "Some checks failing" },
  down: { dot: "bg-red-500", label: "API unreachable" },
  checking: { dot: "bg-zinc-400", label: "Checking…" },
};

export function HealthIndicator({ intervalMs = 15000 }: { intervalMs?: number }) {
  const [state, setState] = useState<HealthState>("checking");
  const [body, setBody] = useState<ReadyBody | null>(null);

  useEffect(() => {
    let alive = true;
    async function check() {
      try {
        const r = await fetch("/api/health", { cache: "no-store" });
        const b = (await r.json()) as ReadyBody;
        if (alive) {
          setBody(b);
          setState(healthState(r.ok, b));
        }
      } catch {
        if (alive) {
          setBody(null);
          setState("down");
        }
      }
    }
    check();
    const id = setInterval(check, intervalMs);
    return () => {
      alive = false;
      clearInterval(id);
    };
  }, [intervalMs]);

  const s = STYLE[state];
  const problems = failedChecks(body);
  return (
    <div className="flex items-center gap-2 text-sm text-zinc-600" role="status" title={problems.join("\n") || s.label}>
      <span className={`inline-block h-2.5 w-2.5 rounded-full ${s.dot}`} aria-hidden />
      <span>{s.label}</span>
      {body?.version ? <span className="text-zinc-400">v{body.version}</span> : null}
    </div>
  );
}
