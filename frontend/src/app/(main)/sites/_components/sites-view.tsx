"use client";

import * as React from "react";

import { ChevronDown, Download, Plus, Search, Upload, X } from "lucide-react";
import { useRouter, useSearchParams } from "next/navigation";
import { toast } from "sonner";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import {
  Pagination,
  PaginationContent,
  PaginationItem,
  PaginationNext,
  PaginationPrevious,
} from "@/components/ui/pagination";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import {
  DropdownMenu,
  DropdownMenuCheckboxItem,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";

import { fetchGroups, fetchMe, fetchMemberOptions, fetchProviders, fetchSite, fetchSites, patchSite } from "./api";
import { CreateSiteDialog } from "./create-site-dialog";
import { ImportDialog } from "./import-dialog";
import {
  type ColVisibility,
  isExternalViewOnly,
  isFinance,
  isPurchasing,
  isSales,
  isSupport,
  linkDetail,
  type Me,
  type SiteLink,
  type SiteRow,
  visibleColumns,
} from "./data";
import { SiteEditForm } from "./site-edit-form";
function fileHref(u: string | null) {
  if (!u) return null;
  if (u.startsWith("http")) return u;
  return `/api/media/${u}`;
}

function fileName(u: string | null) {
  if (!u) return null;
  return u.split("/").pop();
}

function LinkChip({ url, label }: { url: string | null; label: string }) {
  if (!url) return null;
  return (
    <div>
      <a href={url} target="_blank" rel="noreferrer" className="text-primary underline">
        {label}
      </a>
    </div>
  );
}

function SiteLinks({ links, hideSid }: { links: SiteLink[]; hideSid?: boolean }) {
  if (!links.length) return <span className="text-muted-foreground">-</span>;
  return (
    <div className="space-y-1">
      {links.map((l) => (
        <div key={l.id} className="text-xs">
          <span className="font-medium">
            LINK {l.role} {l.service ? `- ${l.service}` : ""}
          </span>
          <div className="text-muted-foreground">
            {linkDetail(l, hideSid)}
          </div>
        </div>
      ))}
    </div>
  );
}

function Cols({ me, cols, row, onEdit }: { me: Me; cols: ColVisibility; row: SiteRow; onEdit: (id: number) => void }) {
  // Role-scoped edit (T23): any role with writable feature fields may open the form.
  // External/External Network hold no edit role, so they get the read-only "View" cell (C39).
  const editable = isSupport(me) || isSales(me) || isFinance(me) || isPurchasing(me);
  const hideSid = isExternalViewOnly(me);
  const baaUrl = fileHref(row.upload_baa);
  return (
    <>
      {cols.situs && (
        <TableCell>
          <div className="font-medium">{row.name ?? row.member_id}</div>
          <div className="text-muted-foreground text-xs">{row.address ?? "-"}</div>
        </TableCell>
      )}
      {cols.layanan && (
        <TableCell>
          {row.sdwan_package && <Badge variant="secondary">{row.sdwan_package}</Badge>}
          {row.project_number && <div className="text-xs">Project: {row.project_number}</div>}
          {row.network_group && <div className="text-xs">Networks: {row.network_name ?? row.network_group}</div>}
          <SiteLinks links={row.member_links} hideSid={hideSid} />
        </TableCell>
      )}
      {cols.timeline && (
        <TableCell>
          <div className="text-xs">Start: {row.online_at ?? "-"}</div>
          <div className="text-xs">Stop: {row.offline_at ?? "-"}</div>
          <div className={row.is_online ? "text-emerald-600" : "text-destructive"}>
            {row.is_online ? "Active" : "Dismantled"}
          </div>
        </TableCell>
      )}
      {cols.baa && (
        <TableCell>
          {row.baa_status_category ?? <span className="text-muted-foreground">-</span>}
          <LinkChip url={baaUrl} label={fileName(row.upload_baa) ?? "BAA"} />
        </TableCell>
      )}
      {cols.po && (
        <TableCell>
          <LinkChip url={fileHref(row.po_file_user)} label="PO dari User" />
          <LinkChip url={fileHref(row.po_file_vendor)} label="PO ke Vendor" />
        </TableCell>
      )}
      {cols.invoice && (
        <TableCell>
          {row.invoice_number ?? <span className="text-muted-foreground">-</span>}
          <LinkChip url={fileHref(row.invoice_file)} label={fileName(row.invoice_file) ?? "Bukti"} />
        </TableCell>
      )}
      {cols.keterangan && (
        <TableCell>
          <span className="line-clamp-2 text-xs">{row.notes ?? "-"}</span>
        </TableCell>
      )}
      <TableCell>
        <Button
          variant="outline"
          size="sm"
          onClick={() => onEdit(row.id)}
          title={editable ? "Ubah situs" : "Lihat detail situs (read-only)"}
        >
          {editable ? "Ubah" : "View"}
        </Button>
      </TableCell>
    </>
  );
}

function headersFor(cols: ColVisibility): string[] {
  const defs: { label: string; col: keyof ColVisibility }[] = [
    { label: "Situs & Address", col: "situs" },
    { label: "Detail Layanan & Project", col: "layanan" },
    { label: "Timeline", col: "timeline" },
    { label: "Status BAA", col: "baa" },
    { label: "PO Dokumen", col: "po" },
    { label: "Invoice", col: "invoice" },
    { label: "Keterangan", col: "keterangan" },
  ];
  return defs.filter((d) => cols[d.col]).map((d) => d.label);
}

export function SitesView() {
  const router = useRouter();
  const [me, setMe] = React.useState<Me | null>(null);
  const [rows, setRows] = React.useState<SiteRow[]>([]);
  const [total, setTotal] = React.useState(0);
  // The API owns the page size (DRF `PAGE_SIZE`); a full page is the only place
  // it is visible, so the label can never disagree with what was served.
  const [pageSize, setPageSize] = React.useState(0);
  const [hasNext, setHasNext] = React.useState(false);
  const [page, setPage] = React.useState(1);
  const searchParams = useSearchParams();
  // C94: bell items land here as `/sites?search=<site name>` — seeded once.
  const [search, setSearch] = React.useState(() => searchParams.get("search") ?? "");
  const [providers, setProviders] = React.useState<string[]>([]);
  // C65: seeded from `?group=` once and never written back — like the provider
  // dropdown (T62), this control does not drive the address bar.
  const [groups, setGroups] = React.useState<string[]>([]);
  // V62: slice links land here as `/sites?sdwan=<name>&status=active`. Seeded
  // once from the URL and never written back — `status` stays URL-only, so no
  // visible status control returns (C52).
  const [sdwan] = React.useState(() => searchParams.get("sdwan") ?? "");
  const [status] = React.useState(() => searchParams.get("status") ?? "");
  // V63: `Top Networks` rows land here as `/sites?network=<id>` — repeatable,
  // like the `?network=` site picker (V34). Seeded once, never written back.
  const [networks] = React.useState(() => searchParams.getAll("network"));
  const [groupsSeed] = React.useState(() => searchParams.getAll("group"));
  const [groupOptions, setGroupOptions] = React.useState<string[]>([]);
  const [providerOptions, setProviderOptions] = React.useState<string[]>([]);
  // C84/V87: display-only AM map for filter labels; value stays bare name.
  const [providerAm, setProviderAm] = React.useState<Record<string, string>>({});
  // C95: bell items land here as `/sites?site=<id>` — open that row inline.
  // Re-derive on every search-param change so a bell click while /sites is
  // already mounted still opens (the page does not remount on client nav).
  const siteSeed = (() => {
    const raw = searchParams.get("site");
    return raw && /^\d+$/.test(raw) ? Number(raw) : null;
  })();
  const [editingId, setEditingId] = React.useState<number | null>(siteSeed);
  const [loading, setLoading] = React.useState(true);
  const [createOpen, setCreateOpen] = React.useState(false);
  const [importOpen, setImportOpen] = React.useState(false);

  React.useEffect(() => {
    fetchMe()
      .then((m) => setMe(m))
      .catch((e) => {
        // V82: a dead session used to leave this page on "Loading session..."
        // forever; send it to the login screen instead.
        if ((e as { status?: number }).status === 401) {
          router.replace("/auth/v1/login?next=/sites");
          return;
        }
        toast.error((e as Error).message);
      });
  }, [router]);

  React.useEffect(() => {
    fetchProviders()
      .then((p) => setProviderOptions(p))
      .catch((e) => toast.error((e as Error).message));
    fetchMemberOptions()
      .then((o) => setProviderAm(o.provider_am ?? {}))
      .catch(() => setProviderAm({}));
  }, []);

  React.useEffect(() => {
    fetchGroups()
      .then((g) => {
        setGroupOptions(g);
        // C65/V70: only names the server offers are selected; an unknown name
        // in the URL would otherwise silently narrow to an empty grid.
        setGroups(groupsSeed.filter((name) => g.includes(name)));
      })
      .catch((e) => toast.error((e as Error).message));
  }, [groupsSeed]);

  const load = React.useCallback(async () => {
    setLoading(true);
    try {
      const data = await fetchSites({ page, search, providers, groups, sdwan, status, networks });
      let results = data.results;
      if (siteSeed && !results.some((r) => r.id === siteSeed)) {
        // C95: off-page bell target — fetch and prepend so it can open inline.
        try {
          results = [await fetchSite(siteSeed), ...results];
        } catch {
          setEditingId(null);
        }
      }
      setRows(results);
      setTotal(data.count);
      setHasNext(Boolean(data.next));
      // A full page (one with `next`) reveals the served size; page 1 reveals it
      // for small result sets too. Later partial pages keep the known size.
      if (page === 1 || data.next) setPageSize(data.results.length);
    } catch (e) {
      toast.error((e as Error).message);
    } finally {
      setLoading(false);
    }
  }, [page, search, providers, groups, sdwan, status, networks, siteSeed]);

  React.useEffect(() => {
    void load();
  }, [load]);

  // C95: a bell click navigates to /sites?site=<id> without remounting this
  // view, so open the target whenever the seed changes.
  React.useEffect(() => {
    if (siteSeed) setEditingId(siteSeed);
  }, [siteSeed]);

  // C95: scroll the bell-opened row into view once the table renders it.
  React.useEffect(() => {
    if (editingId == null) return;
    document.querySelector(`[data-site-id="${editingId}"]`)?.scrollIntoView({ block: "center" });
  }, [editingId, rows]);

  const applyEdit = React.useCallback((updated: SiteRow) => {
    setRows((prev) => prev.map((r) => (r.id === updated.id ? updated : r)));
  }, []);

  const saveScalars = React.useCallback(
    async (id: number, payload: Record<string, unknown>) => {
      try {
        const updated = await patchSite(id, payload);
        applyEdit(updated);
        setEditingId(null);
        toast.success("Saved");
      } catch (e) {
        toast.error((e as Error).message);
      }
    },
    [applyEdit],
  );

  if (!me) {
    return <div className="p-6">Loading session...</div>;
  }

  const cols = visibleColumns(me);
  const headerList = headersFor(cols);
  const colSpan = headerList.length + 1;
  const pageCount = pageSize ? Math.max(Math.ceil(total / pageSize), 1) : page;
  const hasPrev = page > 1;

  let body: React.ReactNode;
  if (loading) {
    body = <div className="p-6 text-center text-muted-foreground">Loading...</div>;
  } else if (rows.length === 0) {
    body = <div className="p-6 text-center text-muted-foreground">Tidak ada situs.</div>;
  } else {
    body = (
      <>
        <Table className="table-fixed [&_td]:whitespace-normal [&_th]:whitespace-normal">
          <colgroup>
            <col className="w-[24%]" />
            <col className="w-[20%]" />
            <col />
            <col />
            <col />
            <col />
            <col />
            <col className="w-[10%]" />
          </colgroup>
            <TableHeader>
              <TableRow>
                {headerList.map((h) => (
                  <TableHead key={h}>{h}</TableHead>
                ))}
                <TableHead>Action</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {rows.map((row) =>
                editingId === row.id ? (
                  <TableRow key={row.id} data-site-id={row.id}>
                    <TableCell colSpan={colSpan}>
                      <SiteEditForm
                        me={me}
                        row={row}
                        onSave={saveScalars}
                        onDone={() => setEditingId(null)}
                        onRowUpdate={applyEdit}
                      />
                    </TableCell>
                  </TableRow>
                ) : (
                  <TableRow
                    key={row.id}
                    data-site-id={row.id}
                    className={!row.is_online ? "text-muted-foreground" : undefined}
                  >
                    <Cols me={me} cols={cols} row={row} onEdit={setEditingId} />
                  </TableRow>
                ),
              )}
            </TableBody>
        </Table>
        <div className="flex items-center justify-between">
          <Pagination>
            <PaginationContent>
              <PaginationItem>
                <PaginationPrevious
                  href="#"
                  onClick={(e) => {
                    e.preventDefault();
                    if (hasPrev) setPage(page - 1);
                  }}
                  className={!hasPrev ? "pointer-events-none opacity-50" : undefined}
                />
              </PaginationItem>
              <PaginationItem>
                <span className="text-muted-foreground text-sm">
                  Page {page} / {pageCount}
                </span>
              </PaginationItem>
              <PaginationItem>
                <PaginationNext
                  href="#"
                  onClick={(e) => {
                    e.preventDefault();
                    if (hasNext) setPage(page + 1);
                  }}
                  className={!hasNext ? "pointer-events-none opacity-50" : undefined}
                />
              </PaginationItem>
            </PaginationContent>
          </Pagination>
        </div>
      </>
    );
  }

  return (
    <div className="space-y-4">
      <div className="flex items-center justify-between">
        <div>
          <div className="font-medium tracking-tight">Sites</div>
          <div className="text-muted-foreground text-sm">
            {rows.length === 0
              ? `0 dari ${total} situs`
              : `${(page - 1) * pageSize + 1}–${(page - 1) * pageSize + rows.length} dari ${total} situs`}
          </div>
        </div>
        <div className="flex items-center gap-2">
          {isSupport(me) && (
            <Button onClick={() => setCreateOpen(true)}>
              <Plus className="size-4" /> Tambah Situs Baru
            </Button>
          )}
          {!isExternalViewOnly(me) && (
            <Button variant="outline" asChild>
              <a href="/api/backend/members/sites/export">
                <Download className="size-4" /> Download XLSX
              </a>
            </Button>
          )}
          {me.is_superuser && (
            <Button variant="outline" onClick={() => setImportOpen(true)}>
              <Upload className="size-4" /> Import XLSX
            </Button>
          )}
        </div>
      </div>

      <div className="flex items-center gap-2">
        <div className="relative w-72">
          <Search className="absolute top-2.5 left-2.5 size-4 text-muted-foreground" />
          <Input
            className="pl-8"
            placeholder="Pencarian sites..."
            value={search}
            onChange={(e) => {
              setSearch(e.target.value);
              setPage(1);
            }}
          />
          {search && (
            <button
              type="button"
              aria-label="Clear search"
              className="absolute top-2.5 right-2 text-muted-foreground"
              onClick={() => {
                setSearch("");
                setPage(1);
              }}
            >
              <X className="size-4" />
            </button>
          )}
        </div>

        <DropdownMenu>
          <DropdownMenuTrigger asChild>
            <Button variant="outline" className="w-48 justify-between font-normal">
              {providers.length === 0 ? "Semua Provider" : `${providers.length} Provider`}
              <ChevronDown className="size-4 opacity-50" />
            </Button>
          </DropdownMenuTrigger>
          <DropdownMenuContent align="start" className="max-h-72 overflow-y-auto">
            {providerOptions.length === 0 && (
              <div className="px-2 py-1.5 text-sm text-muted-foreground">Tidak ada provider.</div>
            )}
            {providerOptions.map((p) => (
              <DropdownMenuCheckboxItem
                key={p}
                checked={providers.includes(p)}
                onSelect={(e) => e.preventDefault()}
                onCheckedChange={(on) => {
                  setProviders((prev) => (on ? [...prev, p] : prev.filter((x) => x !== p)));
                  setPage(1);
                }}
              >
                {providerAm[p] ? `${p} (${providerAm[p]})` : p}
              </DropdownMenuCheckboxItem>
            ))}
            {providers.length > 0 && (
              <>
                <DropdownMenuSeparator />
                <DropdownMenuItem
                  onSelect={() => {
                    setProviders([]);
                    setPage(1);
                  }}
                >
                  <X className="size-4" /> Reset
                </DropdownMenuItem>
              </>
            )}
          </DropdownMenuContent>
        </DropdownMenu>

        <DropdownMenu>
          <DropdownMenuTrigger asChild>
            <Button variant="outline" className="w-48 justify-between font-normal">
              {groups.length === 0 ? "Semua Group" : `${groups.length} Group`}
              <ChevronDown className="size-4 opacity-50" />
            </Button>
          </DropdownMenuTrigger>
          <DropdownMenuContent align="start" className="max-h-72 overflow-y-auto">
            {groupOptions.length === 0 && (
              <div className="px-2 py-1.5 text-sm text-muted-foreground">Tidak ada group.</div>
            )}
            {groupOptions.map((g) => (
              <DropdownMenuCheckboxItem
                key={g}
                checked={groups.includes(g)}
                onSelect={(e) => e.preventDefault()}
                onCheckedChange={(on) => {
                  setGroups((prev) => (on ? [...prev, g] : prev.filter((x) => x !== g)));
                  setPage(1);
                }}
              >
                {g}
              </DropdownMenuCheckboxItem>
            ))}
            {groups.length > 0 && (
              <>
                <DropdownMenuSeparator />
                <DropdownMenuItem
                  onSelect={() => {
                    setGroups([]);
                    setPage(1);
                  }}
                >
                  <X className="size-4" /> Reset
                </DropdownMenuItem>
              </>
            )}
          </DropdownMenuContent>
        </DropdownMenu>
      </div>

      <Card>
        <CardContent className="space-y-4 p-4">{body}</CardContent>
      </Card>
      <CreateSiteDialog open={createOpen} onOpenChange={setCreateOpen} />
      <ImportDialog open={importOpen} onOpenChange={setImportOpen} onImported={load} />
    </div>
  );
}
