import { useState } from "react";
import { toast } from "sonner";

import { useMeMutation, useNotificationSettings } from "@/api/me.hooks";
import {
  CHANNELS,
  NOTIFICATION_KINDS,
  type Channel,
  type NotificationKind,
  type NotificationSetting,
} from "@/api/me.schemas";
import { PageHeader } from "@/components/page-header";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { matrixFrom } from "@/features/platform/helpers";
import { QueryState } from "@/features/platform/query-state";
import { useT } from "@/i18n";
import { T } from "@/i18n/t";

function Matrix({ initial }: { initial: NotificationSetting[] }) {
  const t = useT();
  const p = t.platform;
  const s = p.notificationSettings;
  const save = useMeMutation("saveNotificationSettings");
  const [items, setItems] = useState(() => matrixFrom(initial));
  const toggle = (kind: NotificationKind, channel: Channel, enabled: boolean) =>
    setItems((xs) =>
      xs.map((x) =>
        x.kind === kind && x.channel === channel ? { ...x, enabled } : x,
      ),
    );
  const channelLabel: Record<Channel, string> = {
    in_app: s.inApp,
    email: s.email,
  };
  return (
    <div className="space-y-4">
      <Table>
        <TableHeader>
          <TableRow>
            <TableHead>
              <T>{s.type}</T>
            </TableHead>
            {CHANNELS.map((c) => (
              <TableHead key={c}>
                <T>{channelLabel[c]}</T>
              </TableHead>
            ))}
          </TableRow>
        </TableHeader>
        <TableBody>
          {NOTIFICATION_KINDS.map((kind) => (
            <TableRow key={kind}>
              <TableCell>
                <T>{p.notifications.kind[kind]}</T>
              </TableCell>
              {CHANNELS.map((channel) => {
                const on = items.find(
                  (x) => x.kind === kind && x.channel === channel,
                )?.enabled;
                return (
                  <TableCell key={channel}>
                    <Checkbox
                      aria-label={`${p.notifications.kind[kind]}: ${channelLabel[channel]}`}
                      checked={!!on}
                      onCheckedChange={(v) => toggle(kind, channel, v === true)}
                    />
                  </TableCell>
                );
              })}
            </TableRow>
          ))}
        </TableBody>
      </Table>
      <T as="p" className="text-sm text-muted-foreground">
        {s.emailNote}
      </T>
      <Button
        disabled={save.isPending}
        onClick={() =>
          save.mutate(items, { onSuccess: () => toast.success(p.common.saved) })
        }
      >
        <T>{save.isPending ? p.common.saving : p.common.save}</T>
      </Button>
    </div>
  );
}

export function NotificationSettingsPage() {
  const t = useT();
  const s = t.platform.notificationSettings;
  const settings = useNotificationSettings();
  return (
    <section aria-labelledby="notif-settings-title" className="space-y-4">
      <PageHeader id="notif-settings-title" title={s.title} lead={s.lead} />
      <QueryState query={settings}>
        {(d) => <Matrix initial={d.items} />}
      </QueryState>
    </section>
  );
}
