/**
 * "clerk": sessions come from Clerk. Used when a Clerk publishable key is configured.
 * "local": accounts from User Management sign in with email and password. Needs no
 *          internet access or third-party account.
 */
export const AUTH_MODE: "clerk" | "local" =
  process.env.NEXT_PUBLIC_AUTH_MODE === "local" || process.env.NEXT_PUBLIC_AUTH_MODE === "clerk"
    ? process.env.NEXT_PUBLIC_AUTH_MODE
    : process.env.NEXT_PUBLIC_CLERK_PUBLISHABLE_KEY
      ? "clerk"
      : "local";

export const SESSION_COOKIE = "optisched_session";

/** The API address as seen from the Next.js server, which may differ from the browser's. */
export const SERVER_API_URL =
  process.env.OPTISCHED_API_URL ??
  process.env.NEXT_PUBLIC_OPTISCHED_API_URL ??
  "http://127.0.0.1:8000";
