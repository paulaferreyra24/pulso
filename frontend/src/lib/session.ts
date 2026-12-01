import "server-only";
import { cookies } from "next/headers";

/**
 * The session token lives in an httpOnly cookie that only the Next.js server reads; it is
 * forwarded to the API as a Bearer token. Browser scripts can never see it (ADR-0005).
 */
const COOKIE = "pulso_session";

export async function getToken(): Promise<string | undefined> {
  return (await cookies()).get(COOKIE)?.value;
}

/** Only callable from a Server Action (cookies cannot be set while rendering). */
export async function setSession(token: string, expiresAt: string): Promise<void> {
  (await cookies()).set(COOKIE, token, {
    httpOnly: true,
    secure: process.env.NODE_ENV === "production",
    sameSite: "lax",
    path: "/",
    expires: new Date(expiresAt),
  });
}

export async function clearSession(): Promise<void> {
  (await cookies()).delete(COOKIE);
}
