import { zodResolver } from "@hookform/resolvers/zod";
import { useMemo } from "react";
import { useForm } from "react-hook-form";
import { Link, useParams } from "react-router";
import { toast } from "sonner";
import type { z } from "zod";

import { useMeMutation, useTicket } from "@/api/me.hooks";
import type { Ticket } from "@/api/me.schemas";
import { PageHeader } from "@/components/page-header";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Textarea } from "@/components/ui/textarea";
import { Field, Submit } from "@/features/platform/form";
import { describe, useFmt } from "@/features/platform/format";
import { EmptyState, QueryState } from "@/features/platform/query-state";
import { LIMITS, messageSchema } from "@/features/platform/schemas";
import { useT } from "@/i18n";
import { T } from "@/i18n/t";

function ReplyForm({ ticketId }: { ticketId: string }) {
  const t = useT();
  const s = t.platform.support;
  const send = useMeMutation("postTicketMessage");
  const schema = useMemo(() => messageSchema(t), [t]);
  const { register, handleSubmit, formState, reset } = useForm<
    z.infer<typeof schema>
  >({
    resolver: zodResolver(schema),
    defaultValues: { body: "" },
  });
  const { errors } = formState;
  return (
    <form
      noValidate
      className="space-y-3"
      onSubmit={handleSubmit((v) =>
        send.mutate(
          { id: ticketId, body: v.body },
          { onSuccess: () => reset() },
        ),
      )}
    >
      <Field id="reply-body" label={s.reply} error={errors.body?.message}>
        <Textarea
          rows={4}
          maxLength={LIMITS.ticketBody}
          {...describe("reply-body", errors.body)}
          {...register("body")}
        />
      </Field>
      <Submit
        busy={send.isPending}
        label={t.platform.common.send}
        busyLabel={t.platform.common.sending}
      />
    </form>
  );
}

function Thread({ ticket }: { ticket: Ticket }) {
  const t = useT();
  const s = t.platform.support;
  const fmt = useFmt();
  const close = useMeMutation("closeTicket");
  const messages = ticket.messages ?? [];
  const closed = ticket.status === "closed";
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-2 text-sm">
        <Badge variant="secondary">
          <T>{s.status[ticket.status]}</T>
        </Badge>
        <T>{s.category[ticket.category]}</T>
        {ticket.order_id && (
          <Link
            to={`/orders/${encodeURIComponent(ticket.order_id)}`}
            className="underline"
          >
            {ticket.order_id}
          </Link>
        )}
      </div>
      <section className="space-y-2">
        <T as="h2" className="text-lg font-semibold">
          {s.messages}
        </T>
        {messages.length === 0 ? (
          <EmptyState text={s.noMessages} />
        ) : (
          <ol className="space-y-3">
            {messages.map((m) => (
              <li key={m.id} className="space-y-1 border-b pb-2">
                <p className="text-xs text-muted-foreground">
                  <T>{m.author_role === "user" ? s.you : s.operator}</T> ·{" "}
                  {fmt.day(m.created_at)}
                </p>
                <p className="text-sm whitespace-pre-wrap">{m.body}</p>
              </li>
            ))}
          </ol>
        )}
      </section>
      {closed ? (
        <T as="p" className="text-sm text-muted-foreground">
          {s.closedNote}
        </T>
      ) : (
        <>
          <ReplyForm ticketId={ticket.id} />
          <Button
            variant="outline"
            disabled={close.isPending}
            onClick={() =>
              close.mutate(ticket.id, {
                onSuccess: () => toast.success(s.closed),
              })
            }
          >
            <T>{s.close}</T>
          </Button>
        </>
      )}
    </div>
  );
}

export function SupportTicketPage() {
  const t = useT();
  const { id = "" } = useParams();
  const ticket = useTicket(id);
  return (
    <section aria-labelledby="ticket-title" className="space-y-4">
      <PageHeader
        id="ticket-title"
        title={ticket.data?.subject ?? t.platform.support.title}
        lead={t.platform.support.lead}
      />
      <Button asChild variant="link" className="px-0">
        <Link to="/support">
          <T>{t.platform.common.back}</T>
        </Link>
      </Button>
      <QueryState query={ticket}>{(x) => <Thread ticket={x} />}</QueryState>
    </section>
  );
}
