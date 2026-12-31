import { cookies } from "next/headers";

import { BACKONE_API_URL, COOKIE_ACCESS, COOKIE_REFRESH, COOKIE_REMEMBER, REFRESH_MAX_AGE } from "@/config/backend";

function baseCookieOptions() {
  return {
    httpOnly: true,
    secure: process.env.NODE_ENV === "production",
    sameSite: "lax",
    path: "/",
  } as const;
}

export async function setAuthCookies(access: string, refresh?: string, remember?: boolean) {
  const store = await cookies();
  // C92/V100: checked -> 30-day persistent cookies; unchecked -> session
  // cookies (no maxAge, gone on browser close). The bo_remember marker lets
  // rotateTokens re-issue cookies in the SAME mode.
  const lifetime = remember ? { maxAge: REFRESH_MAX_AGE } : {};
  // access cookie is session-only when unchecked too (V100: no Max-Age/Expires)
  store.set(COOKIE_ACCESS, access, { ...baseCookieOptions(), ...lifetime });
  if (refresh) store.set(COOKIE_REFRESH, refresh, { ...baseCookieOptions(), ...lifetime });
  store.set(COOKIE_REMEMBER, remember ? "1" : "", { ...baseCookieOptions(), ...lifetime });
}

export function isRememberModeFromCookie(value: string | undefined) {
  return value === "1";
}

export async function clearAuthCookies() {
  const store = await cookies();
  store.delete(COOKIE_ACCESS);
  store.delete(COOKIE_REFRESH);
  store.delete(COOKIE_REMEMBER);
}

export async function getAccessToken() {
  return (await cookies()).get(COOKIE_ACCESS)?.value ?? null;
}

/** Exchange a refresh token with the Django backend for a new access+refresh pair. */
export async function rotateTokens(): Promise<boolean> {
  const store = await cookies();
  const refresh = store.get(COOKIE_REFRESH)?.value;
  if (!refresh) return false;

  const res = await fetch(`${BACKONE_API_URL}/api/auth/token/refresh/`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ refresh }),
    cache: "no-store",
  });
  if (!res.ok) {
    await clearAuthCookies();
    return false;
  }
  const data = (await res.json()) as { access: string; refresh?: string };
  await setAuthCookies(
    data.access,
    data.refresh ?? refresh,
    isRememberModeFromCookie(store.get(COOKIE_REMEMBER)?.value),
  );
  return true;
}

/** Authenticated fetch to Django with silent one-shot refresh on 401. */
export async function backendFetch(path: string, init: RequestInit = {}): Promise<Response> {
  let access = await getAccessToken();
  const headers = new Headers(init.headers);
  if (access) headers.set("Authorization", `Bearer ${access}`);

  let res = await fetch(`${BACKONE_API_URL}${path}`, { ...init, headers, cache: "no-store" });

  if (res.status === 401 && (await rotateTokens())) {
    access = await getAccessToken();
    if (access) headers.set("Authorization", `Bearer ${access}`);
    res = await fetch(`${BACKONE_API_URL}${path}`, { ...init, headers, cache: "no-store" });
  }
  return res;
}

/** `/api/auth/me/` flags used by server-side route guards (V41/V51). Fails closed to no-groups. */
export async function getMeAccess(): Promise<{ isSuperuser: boolean; groups: string[] }> {
  try {
    const res = await backendFetch("/api/auth/me/");
    if (!res.ok) return { isSuperuser: false, groups: [] };
    const data = (await res.json()) as { is_superuser?: boolean; groups?: string[] };
    return { isSuperuser: data.is_superuser ?? false, groups: data.groups ?? [] };
  } catch {
    return { isSuperuser: false, groups: [] };
  }
}
