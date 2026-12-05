import { useState } from "react";
import { Link } from "react-router";

import { flatItems, useMeMutation, useNotifications } from "@/api/me.hooks";
import type { Notification } from "@/api/me.schemas";
import { Ka } from "@/components/ka";
import { PageHeader } from "@/components/page-header";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  Card,
  CardAction,
  CardContent,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import { Checkbox } from "@/components/ui/checkbox";
import { Label } from "@/components/ui/label";
import { useFmt } from "@/features/platform/format";
import { internalLink } from "@/features/platform/helpers";
import {
  EmptyState,
  LoadMore,
  QueryState,
} from "@/features/platform/query-state";
import { useT } from "@/i18n";
import { T } from "@/i18n/t";

function Item({ n }: { n: Notification }) {
  const t = useT();
  const p = t.platform.notifications;
  const fmt = useFmt();
  const read = useMeMutation("readNotification");
  const to = internalLink(n);
  return (
    <Card>
      <CardHeader>
        <CardTitle className="flex flex-wrap items-center gap-2">
          {!n.read_at && (
            <Badge>
              <T>{p.unread}</T>
            </Badge>
          )}
          <T className="text-sm text-muted-foreground">{p.kind[n.kind]}</T>
          <Ka>{n.title}</Ka>
        </CardTitle>
        {!n.read_at && (
          <CardAction>
            <Button
              size="sm"
              variant="outline"
              disabled={read.isPending}
              onClick={() => read.mutate(n.id)}
            >
              <T>{p.markRead}</T>
            </Button>
          </CardAction>
        )}
      </CardHeader>
      <CardContent className="space-y-2 text-sm">
        <Ka as="p">{n.body}</Ka>
        <p className="text-muted-foreground">{fmt.day(n.created_at)}</p>
        {to && (
          <Button asChild size="sm" variant="link" className="px-0">
            <Link to={to} onClick={() => !n.read_at && read.mutate(n.id)}>
              <T>{n.order_id && !n.link ? p.openOrder : p.openLink}</T>
            </Link>
          </Button>
        )}
      </CardContent>
    </Card>
  );
}

export function NotificationsPage() {
  const t = useT();
  const p = t.platform.notifications;
  const [unread, setUnread] = useState(false);
  const list = useNotifications(unread);
  const readAll = useMeMutation("readAllNotifications");
  return (
    <section aria-labelledby="notifications-title" className="space-y-4">
      <PageHeader id="notifications-title" title={p.title} lead={p.lead} />
      <div className="flex flex-wrap items-center gap-4">
        <div className="flex items-center gap-2">
          <Checkbox
            id="unread-only"
            checked={unread}
            onCheckedChange={(v) => setUnread(v === true)}
          />
          <Label htmlFor="unread-only">
            <T>{p.unreadOnly}</T>
          </Label>
        </div>
        <Button
          variant="outline"
          size="sm"
          disabled={readAll.isPending}
          onClick={() => readAll.mutate(undefined)}
        >
          <T>{p.markAll}</T>
        </Button>
      </div>
      <QueryState query={list}>
        {(data) => {
          const items = flatItems(data.pages);
          if (items.length === 0) return <EmptyState text={p.empty} />;
          return (
            <>
              <ul className="space-y-3">
                {items.map((n) => (
                  <li key={n.id}>
                    <Item n={n} />
                  </li>
                ))}
              </ul>
              <LoadMore {...list} />
            </>
          );
        }}
      </QueryState>
    </section>
  );
}
