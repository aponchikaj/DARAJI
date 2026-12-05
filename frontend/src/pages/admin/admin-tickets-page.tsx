import { useState } from "react";
import { Link } from "react-router";
import { toast } from "sonner";

import {
  flatItems,
  useAdminTicket,
  useAdminTickets,
  useMeMutation,
} from "@/api/me.hooks";
import {
  TICKET_STATUSES,
  type Ticket,
  type TicketStatus,
} from "@/api/me.schemas";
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
import { Label } from "@/components/ui/label";
import {
  NativeSelect,
  NativeSelectOption,
} from "@/components/ui/native-select";
import { Textarea } from "@/components/ui/textarea";
import { useFmt } from "@/features/platform/format";
import {
  EmptyState,
  LoadMore,
  QueryState,
} from "@/features/platform/query-state";
import { LIMITS } from "@/features/platform/schemas";
import { useT } from "@/i18n";
import { T } from "@/i18n/t";

/** GET /api/admin/tickets/{id}: the full message thread, loaded when opened. */
function Thread({ ticketId }: { ticketId: string }) {
  const t = useT();
  const p = t.platform;
  const fmt = useFmt();
  const detail = useAdminTicket(ticketId);
  return (
    <QueryState query={detail} rows={1}>
      {(d) =>
        !d.messages?.length ? (
          <EmptyState text={p.support.noMessages} />
        ) : (
          <ol className="space-y-2">
            {d.messages.map((m) => (
              <li key={m.id} className="border-b pb-1">
                <p className="text-xs text-muted-foreground">
                  <T>
                    {m.author_role === "user"
                      ? p.admin.user
                      : p.support.operator}
                  </T>{" "}
                  · {fmt.day(m.created_at)}
                </p>
                <p className="whitespace-pre-wrap">{m.body}</p>
              </li>
            ))}
          </ol>
        )
      }
    </QueryState>
  );
}

function Row({ ticket }: { ticket: Ticket }) {
  const t = useT();
  const p = t.platform;
  const s = p.support;
  const fmt = useFmt();
  const [status, setStatus] = useState<TicketStatus>(ticket.status);
  const [reply, setReply] = useState("");
  const [open, setOpen] = useState(false);
  const setTicketStatus = useMeMutation("setTicketStatus");
  const send = useMeMutation("adminTicketMessage");
  const sid = `ticket-status-${ticket.id}`;
  const rid = `ticket-reply-${ticket.id}`;
  return (
    <Card>
      <CardHeader>
        <CardTitle className="flex flex-wrap items-center gap-2">
          <span>{ticket.subject}</span>
          <T className="text-sm text-muted-foreground">
            {s.category[ticket.category]}
          </T>
        </CardTitle>
        <CardAction>
          <Badge variant="secondary">
            <T>{s.status[ticket.status]}</T>
          </Badge>
        </CardAction>
      </CardHeader>
      <CardContent className="space-y-3 text-sm">
        <p className="text-muted-foreground">
          {ticket.email ?? "—"} · {fmt.day(ticket.created_at)}
          {ticket.order_id && (
            <>
              {" · "}
              <Link
                to={`/audit?order=${encodeURIComponent(ticket.order_id)}`}
                className="underline"
              >
                {ticket.order_id}
              </Link>
            </>
          )}
        </p>
        <Button
          size="sm"
          variant="link"
          className="px-0"
          aria-expanded={open}
          onClick={() => setOpen((o) => !o)}
        >
          <T>{open ? p.admin.hideThread : p.admin.showThread}</T>
        </Button>
        {open && <Thread ticketId={ticket.id} />}
        <div className="space-y-1.5">
          <Label htmlFor={rid}>
            <T>{p.admin.reply}</T>
          </Label>
          <Textarea
            id={rid}
            maxLength={LIMITS.ticketBody}
            value={reply}
            onChange={(e) => setReply(e.target.value)}
          />
          <Button
            size="sm"
            disabled={!reply.trim() || send.isPending}
            onClick={() =>
              send.mutate(
                { id: ticket.id, body: reply.trim() },
                {
                  onSuccess: () => {
                    setReply("");
                    toast.success(p.admin.replySent);
                  },
                },
              )
            }
          >
            <T>{p.common.send}</T>
          </Button>
        </div>
        <div className="flex flex-wrap items-end gap-2">
          <div className="space-y-1.5">
            <Label htmlFor={sid}>
              <T>{p.disputes.statusLabel}</T>
            </Label>
            <NativeSelect
              id={sid}
              value={status}
              onChange={(e) => setStatus(e.target.value as TicketStatus)}
            >
              {TICKET_STATUSES.map((x) => (
                <NativeSelectOption key={x} value={x}>
                  {s.status[x]}
                </NativeSelectOption>
              ))}
            </NativeSelect>
          </div>
          <Button
            size="sm"
            variant="outline"
            disabled={status === ticket.status || setTicketStatus.isPending}
            onClick={() =>
              setTicketStatus.mutate(
                { id: ticket.id, status },
                { onSuccess: () => toast.success(p.admin.statusChanged) },
              )
            }
          >
            <T>{p.admin.setStatus}</T>
          </Button>
        </div>
      </CardContent>
    </Card>
  );
}

export function AdminTicketsPage() {
  const t = useT();
  const p = t.platform;
  const [status, setStatus] = useState<TicketStatus | "">("waiting_support");
  const list = useAdminTickets(status);
  return (
    <section aria-labelledby="admin-tickets-title" className="space-y-4">
      <PageHeader
        id="admin-tickets-title"
        title={p.admin.ticketsTitle}
        lead={p.admin.ticketsLead}
      />
      <div className="flex items-center gap-2">
        <Label htmlFor="ticket-filter">
          <T>{p.disputes.statusLabel}</T>
        </Label>
        <NativeSelect
          id="ticket-filter"
          value={status}
          onChange={(e) => setStatus(e.target.value as TicketStatus | "")}
        >
          <NativeSelectOption value="">{p.common.all}</NativeSelectOption>
          {TICKET_STATUSES.map((x) => (
            <NativeSelectOption key={x} value={x}>
              {p.support.status[x]}
            </NativeSelectOption>
          ))}
        </NativeSelect>
      </div>
      <QueryState query={list}>
        {(data) => {
          const items = flatItems(data.pages);
          if (items.length === 0) return <EmptyState text={p.admin.empty} />;
          return (
            <>
              <ul className="space-y-3">
                {items.map((x) => (
                  <li key={`${x.id}-${x.status}`}>
                    <Row ticket={x} />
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
