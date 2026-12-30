import type { Page, SiteLink, SiteRow } from "./data";

async function jsonOrThrow<T>(res: Response): Promise<T> {
  const body = (await res.json().catch(() => ({}))) as { detail?: string };
  if (!res.ok) {
    // Status travels with the error so a caller can tell "session gone" from
    // "server said no" (V82).
    throw Object.assign(new Error(body.detail ?? `Request failed (${res.status})`), {
      status: res.status,
    });
  }
  return body as T;
}

export async function fetchMe() {
  const res = await fetch("/api/auth/me");
  return jsonOrThrow<import("./data").Me>(res);
}

export async function fetchSites(params: {
  page: number;
  search?: string;
  providers?: string[];
  // C65: repeatable, ORed across selected groups. Names, not ids (C65).
  groups?: string[];
  // V62: slice links carry these, so the grid's count matches the pie slice.
  sdwan?: string;
  status?: string;
  // V63: a `Top Networks` row carries the network id, never a status.
  networks?: string[];
}) {
  const q = new URLSearchParams();
  q.set("page", String(params.page));
  if (params.search) q.set("search", params.search);
  for (const p of params.providers ?? []) q.append("provider", p);
  if (params.sdwan) q.set("sdwan", params.sdwan);
  if (params.status) q.set("status", params.status);
  for (const n of params.networks ?? []) q.append("network", n);
  for (const g of params.groups ?? []) q.append("group", g);
  const res = await fetch(`/api/backend/members/sites?${q.toString()}`);
  return jsonOrThrow<Page<SiteRow>>(res);
}

export async function fetchNetworks() {
  const res = await fetch("/api/backend/networks");
  const data = await jsonOrThrow<Page<import("./data").NetworkOption>>(res);
  return data.results;
}

export async function patchSite(id: number, payload: Record<string, unknown>) {
  const res = await fetch(`/api/backend/members/sites/${id}/`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  return jsonOrThrow<SiteRow>(res);
}

export async function uploadSiteFile(id: number, field: string, file: File) {
  const form = new FormData();
  form.append(field, file);
  const res = await fetch(`/api/backend/members/sites/${id}/upload/`, {
    method: "POST",
    body: form,
  });
  return jsonOrThrow<SiteRow>(res);
}
export async function deleteSiteFile(id: number, field: string) {
  const res = await fetch(`/api/backend/members/sites/${id}/delete-file/`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ field }),
  });
  return jsonOrThrow<SiteRow>(res);
}

export async function createSite(payload: Record<string, unknown>) {
  const res = await fetch("/api/backend/members/sites", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  return jsonOrThrow<SiteRow>(res);
}
export async function fetchSite(id: number) {
  const res = await fetch(`/api/backend/members/sites/${id}`);
  return jsonOrThrow<SiteRow>(res);
}

export async function fetchLinkServices() {
  const res = await fetch("/api/backend/members/links/services/");
  const data = await jsonOrThrow<{ id: number; name: string }[]>(res);
  return Array.isArray(data) ? data : [];
}
export type MemberOptions = {
  sdwan_package: string[];
  // C59: server-declared default package name the create dialog preselects.
  default_sdwan_package: string;
  baa_status_category: string[];
  role: string[];
  provider: string[];
  // C84/V87: display-only AM map, keyed by provider name.
  provider_am: Record<string, string>;
};

export async function fetchMemberOptions() {
  const res = await fetch("/api/backend/members/options/");
  return jsonOrThrow<MemberOptions>(res);
}

export async function fetchProviders() {
  const res = await fetch("/api/backend/members/sites/providers/");
  return jsonOrThrow<string[]>(res);
}

export async function fetchGroups() {
  const res = await fetch("/api/backend/members/sites/groups/");
  return jsonOrThrow<string[]>(res);
}

export async function createSiteLink(memberId: number, link: Partial<SiteLink>) {
  const payload: Record<string, unknown> = { ...link, member: memberId };
  const res = await fetch("/api/backend/members/links/", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  return jsonOrThrow<SiteLink>(res);
}

export async function patchSiteLink(id: number, link: Record<string, unknown>) {
  const res = await fetch(`/api/backend/members/links/${id}/`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(link),
  });
  return jsonOrThrow<SiteLink>(res);
}

export async function deleteSiteLink(id: number) {
  const res = await fetch(`/api/backend/members/links/${id}/`, { method: "DELETE" });
  if (!res.ok) throw new Error(`Request failed (${res.status})`);
}

export type ImportProblem = { sheet: string; row: number; message: string };
export type ImportResult = {
  problems: ImportProblem[];
  changed: Record<string, number>;
  // [sheet, row number, changed-cell count] per row that would change (C73).
  rows: [string, number, number][];
};

// V76/C72: preview and apply share one multipart body; a 400 carries the same
// `problems` payload as a 200, so `jsonOrThrow` (detail-only) cannot be used.
export async function importSitesXlsx(mode: "preview" | "apply", file: File): Promise<ImportResult> {
  const form = new FormData();
  form.append("file", file);
  const res = await fetch(`/api/backend/members/sites/import/${mode}/`, { method: "POST", body: form });
  const body = (await res.json().catch(() => ({}))) as Partial<ImportResult> & { detail?: string };
  if (Array.isArray(body.problems)) return body as ImportResult;
  throw new Error(body.detail ?? `Request failed (${res.status})`);
}

export type ChangeLogRow = {
  id: number;
  created_at: string;
  site: string;
  field: string;
  old_value: string | null;
  new_value: string | null;
  action: "create" | "update" | "delete" | "import";
  user: string | null;
  batch_id: string | null;
};

// C79: internal-only endpoints — External/External Network get a 403 here.
export async function fetchSiteHistory(id: number) {
  const res = await fetch(`/api/backend/members/sites/${id}/history/`);
  return jsonOrThrow<ChangeLogRow[]>(res);
}

export async function fetchHistory(params: { page: number; user?: string; action?: string; dateFrom?: string; dateTo?: string }) {
  const q = new URLSearchParams({ page: String(params.page) });
  if (params.user) q.set("user", params.user);
  if (params.action) q.set("action", params.action);
  if (params.dateFrom) q.set("date_from", params.dateFrom);
  if (params.dateTo) q.set("date_to", params.dateTo);
  const res = await fetch(`/api/backend/members/sites/history/?${q}`);
  return jsonOrThrow<Page<ChangeLogRow>>(res);
}
