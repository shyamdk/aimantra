export type HealthState = "ok" | "degraded" | "down" | "checking";

export type ReadyBody = {
  status?: string;
  version?: string;
  checks?: Record<string, { ok: boolean; detail: string }>;
};

/** Turn the API's /health/ready answer (or a failed request) into one state for the indicator. */
export function healthState(httpOk: boolean | null, body: ReadyBody | null): HealthState {
  if (httpOk === null) return "checking";
  if (!body || !body.checks) return "down";
  return httpOk && body.status === "ok" ? "ok" : "degraded";
}

export function failedChecks(body: ReadyBody | null): string[] {
  return Object.entries(body?.checks ?? {})
    .filter(([, c]) => !c.ok)
    .map(([name, c]) => `${name}: ${c.detail}`);
}
