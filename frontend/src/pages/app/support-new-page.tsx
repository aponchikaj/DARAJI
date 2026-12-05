import { zodResolver } from "@hookform/resolvers/zod";
import { useMemo } from "react";
import { useForm } from "react-hook-form";
import { useNavigate, useSearchParams } from "react-router";
import { toast } from "sonner";
import type { z } from "zod";

import { useMeMutation } from "@/api/me.hooks";
import { TICKET_CATEGORIES } from "@/api/me.schemas";
import { PageHeader } from "@/components/page-header";
import { Input } from "@/components/ui/input";
import {
  NativeSelect,
  NativeSelectOption,
} from "@/components/ui/native-select";
import { Textarea } from "@/components/ui/textarea";
import { Field, Submit } from "@/features/platform/form";
import { describe } from "@/features/platform/format";
import { LIMITS, ticketSchema } from "@/features/platform/schemas";
import { useT } from "@/i18n";

export function SupportNewPage() {
  const t = useT();
  const s = t.platform.support;
  const navigate = useNavigate();
  const [params] = useSearchParams();
  const create = useMeMutation("createTicket");
  const schema = useMemo(() => ticketSchema(t), [t]);
  const orderId = params.get("order") ?? "";
  const { register, handleSubmit, formState } = useForm<z.infer<typeof schema>>(
    {
      resolver: zodResolver(schema),
      defaultValues: {
        subject: "",
        category: orderId ? "order" : "other",
        body: "",
        order_id: orderId,
      },
    },
  );
  const { errors } = formState;
  const onSubmit = handleSubmit((v) =>
    create.mutate(
      { ...v, order_id: v.order_id || undefined },
      {
        onSuccess: (ticket) => {
          toast.success(s.created);
          navigate(`/support/${encodeURIComponent(ticket.id)}`, {
            replace: true,
          });
        },
      },
    ),
  );
  return (
    <section aria-labelledby="support-new-title" className="space-y-4">
      <PageHeader id="support-new-title" title={s.new} lead={s.newLead} />
      <form onSubmit={onSubmit} noValidate className="max-w-xl space-y-4">
        <Field
          id="ticket-subject"
          label={s.subject}
          error={errors.subject?.message}
        >
          <Input
            maxLength={LIMITS.ticketSubject}
            {...describe("ticket-subject", errors.subject)}
            {...register("subject")}
          />
        </Field>
        <Field id="ticket-category" label={s.categoryLabel}>
          <NativeSelect id="ticket-category" {...register("category")}>
            {TICKET_CATEGORIES.map((c) => (
              <NativeSelectOption key={c} value={c}>
                {s.category[c]}
              </NativeSelectOption>
            ))}
          </NativeSelect>
        </Field>
        <Field
          id="ticket-order"
          label={s.orderId}
          error={errors.order_id?.message}
        >
          <Input
            {...describe("ticket-order", errors.order_id)}
            {...register("order_id")}
          />
        </Field>
        <Field id="ticket-body" label={s.body} error={errors.body?.message}>
          <Textarea
            rows={6}
            maxLength={LIMITS.ticketBody}
            {...describe("ticket-body", errors.body)}
            {...register("body")}
          />
        </Field>
        <Submit
          busy={create.isPending}
          label={s.create}
          busyLabel={t.platform.common.sending}
        />
      </form>
    </section>
  );
}
