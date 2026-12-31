"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { Bell } from "lucide-react";
import { useRouter } from "next/navigation";

import { Button } from "@/components/ui/button";
import { Popover, PopoverContent, PopoverTrigger } from "@/components/ui/popover";

// C93/C94/V101/V102: header bell — polls the internal-only notifications
// endpoint every 30s, badge = unread items above the viewer's watermark,
// opening the dropdown posts /seen/ to clear it.
type NotificationField = { field: string; old_value: string | null; new_value: string | null };
type NotificationItem = {
  id: number;
  member: number;
  site_name: string;
  action: string;
  user: string | null;
  fields: NotificationField[];
  created_at: string;
};
type NotificationsPayload = { items: NotificationItem[]; unread: number; latest_id: number };

// C96/V104: three states from existing data — unread count badge, has-items
// filled bell + dot (all read), empty muted bell. Still clickable when empty.

export function NotificationBell({ visible }: { visible: boolean }) {
  const router = useRouter();
  const [open, setOpen] = useState(false);
  const [unread, setUnread] = useState(0);
  const [items, setItems] = useState<NotificationItem[]>([]);
  const seenRef = useRef(false);

  const load = useCallback(async () => {
    const res = await fetch("/api/backend/members/sites/notifications/", { cache: "no-store" });
    if (!res.ok) return;
    const data = (await res.json()) as NotificationsPayload;
    setItems(data.items ?? []);
    setUnread(data.unread ?? 0);
  }, []);

  useEffect(() => {
    if (!visible) return;
    void load();
    const timer = setInterval(() => void load(), 30_000);
    return () => clearInterval(timer);
  }, [visible, load]);

  async function onOpenChange(next: boolean) {
    setOpen(next);
    if (!next) {
      seenRef.current = false;
      return;
    }
    void load();
    if (unread > 0 && !seenRef.current) {
      seenRef.current = true;
      await fetch("/api/backend/members/sites/notifications/seen/", { method: "POST" });
      setUnread(0);
    }
  }

  async function clearAll() {
    const res = await fetch("/api/backend/members/sites/notifications/clear/", { method: "POST" });
    if (!res.ok) return;
    setItems([]);
    setUnread(0);
  }

  if (!visible) return null;

  return (
    <Popover open={open} onOpenChange={(next) => void onOpenChange(next)}>
      <PopoverTrigger asChild>
        <Button size="icon" className="relative" aria-label="Notifikasi perubahan situs">
          {items.length === 0 ? (
            <Bell className="text-muted-foreground" />
          ) : unread > 0 ? (
            <Bell />
          ) : (
            <>
              <Bell className="fill-current" />
              <span className="absolute top-1 right-1 h-2 w-2 rounded-full bg-primary" />
            </>
          )}
          {unread > 0 && (
            <span className="absolute -top-1 -right-1 flex h-4 min-w-4 items-center justify-center rounded-full bg-destructive px-1 text-[10px] font-medium text-white">
              {unread > 99 ? "99+" : unread}
            </span>
          )}
        </Button>
      </PopoverTrigger>
      <PopoverContent align="end" className="w-96 p-0">
        <div className="flex items-center justify-between border-b px-3 py-2">
          <span className="font-medium text-sm">Perubahan Situs Terbaru</span>
          <Button size="sm" variant="ghost" disabled={items.length === 0} onClick={() => void clearAll()}>
            Bersihkan
          </Button>
        </div>
        <div className="max-h-96 overflow-y-auto">
          {items.length === 0 && (
            <p className="px-3 py-6 text-center text-muted-foreground text-sm">Belum ada perubahan.</p>
          )}
          {items.map((item) => (
            <button
              key={item.id}
              type="button"
              className="w-full border-b px-3 py-2 text-left text-sm last:border-b-0 hover:bg-muted"
              onClick={() => {
                setOpen(false);
                router.push(`/sites?site=${item.member}`);
              }}
            >
              <div className="flex items-center justify-between gap-2">
                <span className="truncate font-medium">{item.site_name}</span>
                <span className="shrink-0 text-muted-foreground text-xs">{item.action}</span>
              </div>
              <div className="truncate text-muted-foreground text-xs">
                {item.user ?? "sistem"} · {item.fields.length} field
                {item.fields[0]
                  ? ` · ${item.fields[0].field}: ${item.fields[0].old_value ?? "—"} → ${item.fields[0].new_value ?? "—"}`
                  : ""}
              </div>
            </button>
          ))}
        </div>
      </PopoverContent>
    </Popover>
  );
}
