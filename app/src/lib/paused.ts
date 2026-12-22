import type { components } from "./api-types";

export type SessionView = components["schemas"]["SessionView"];
export type ErrorBody = components["schemas"]["Error"];

/** Thrown by the API client for any non-2xx response, carrying the parsed error body. */
export class ApiError extends Error {
  constructor(public status: number, public body: ErrorBody) {
    super(body.error.code);
  }
}

/** Result of a guarded student write: either the normal value or the distress view to show (S10). */
export type Guarded<T> = { paused: false; value: T } | { paused: true; view: SessionView };

/**
 * Wrap every student write. A 409 SESSION_PAUSED becomes the S10 view (from `details.view`),
 * never a raw error. All other errors are rethrown for the caller (C3).
 */
export async function guardWrite<T>(write: () => Promise<T>): Promise<Guarded<T>> {
  try {
    return { paused: false, value: await write() };
  } catch (e) {
    if (e instanceof ApiError && e.status === 409 && e.body.error.code === "SESSION_PAUSED") {
      const view = e.body.error.details?.view as SessionView | undefined;
      if (view) return { paused: true, view };
    }
    throw e;
  }
}
