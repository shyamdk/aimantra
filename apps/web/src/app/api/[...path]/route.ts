import { forward } from "@/lib/apiProxy";

/** Every /api/* path except /api/health goes to the API service (see lib/apiProxy.ts). */
export const GET = forward;
export const POST = forward;
export const PUT = forward;
export const PATCH = forward;
export const DELETE = forward;
