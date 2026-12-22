import { a } from "@/lib/admin-strings";
import { ApiError } from "./api";

/** Show the API's own message plainly (e.g. SELF_APPROVAL); fall back to a generic line. */
export function errorText(e: unknown): string {
  return e instanceof ApiError && e.message ? e.message : a.errors.generic;
}
