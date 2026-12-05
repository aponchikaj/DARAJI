import { zodResolver } from "@hookform/resolvers/zod";
import { useMemo } from "react";
import { useForm } from "react-hook-form";
import { Link, useNavigate, useParams } from "react-router";
import { toast } from "sonner";
import type { z } from "zod";

import { useOrder } from "@/api/hooks";
import { useMeMutation } from "@/api/me.hooks";
import {
  DISPUTABLE_STATES,
  DISPUTE_REASONS,
  REVIEWABLE_STATES,
} from "@/api/me.schemas";
import type { OrderState, OrderView } from "@/api/schemas";
import { PageHeader } from "@/components/page-header";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  NativeSelect,
  NativeSelectOption,
} from "@/components/ui/native-select";
import { Textarea } from "@/components/ui/textarea";
import { DeliveryPanel } from "@/features/inspection/delivery-panel";
import { moneyView, timeline } from "@/features/order/timeline";
import { Field, FormSection, Submit } from "@/features/platform/form";
import { describe, useFmt } from "@/features/platform/format";
import { QueryState } from "@/features/platform/query-state";
import { disputeSchema, reviewSchema } from "@/features/platform/schemas";
import { useT } from "@/i18n";
import { T } from "@/i18n/t";
import { fill } from "@/lib/format";
import { useUi } from "@/store/ui";

const has = (list: readonly string[], s: OrderState) => list.includes(s);

function DisputeForm({ orderId }: { orderId: string }) {
  const t = useT();
  const p = t.platform;
  const navigate = useNavigate();
  const open = useMeMutation("openDispute");
  const schema = useMemo(() => disputeSchema(t), [t]);
  const { register, handleSubmit, formState } = useForm<z.infer<typeof schema>>(
    {
      resolver: zodResolver(schema),
      defaultValues: { reason: "damaged", description: "" },
    },
  );
  const { errors } = formState;
  const onSubmit = handleSubmit((v) =>
    open.mutate(
      { order_id: orderId, ...v },
      {
        onSuccess: (d) => {
          toast.success(p.order.disputeOpened);
          navigate(`/disputes/${encodeURIComponent(d.id)}`);
        },
      },
    ),
  );
  return (
    <FormSection title={p.order.disputeTitle}>
      <T as="p" className="text-sm text-muted-foreground">
        {p.order.disputeLead}
      </T>
      <form onSubmit={onSubmit} noValidate className="space-y-4">
        <Field id="dispute-reason" label={p.order.reason}>
          <NativeSelect id="dispute-reason" {...register("reason")}>
            {DISPUTE_REASONS.map((r) => (
              <NativeSelectOption key={r} value={r}>
                {p.disputes.reason[r]}
              </NativeSelectOption>
            ))}
          </NativeSelect>
        </Field>
        <Field
          id="dispute-description"
          label={p.order.description}
          hint={p.order.descriptionHint}
          error={errors.description?.message}
        >
          <Textarea
            {...describe("dispute-description", errors.description)}
            maxLength={2000}
            {...register("description")}
          />
        </Field>
        <Submit
          busy={open.isPending}
          label={p.order.submitDispute}
          busyLabel={p.common.sending}
        />
      </form>
    </FormSection>
  );
}

function ReviewForm({ orderId }: { orderId: string }) {
  const t = useT();
  const p = t.platform;
  const review = useMeMutation("createReview");
  const schema = useMemo(() => reviewSchema(t), [t]);
  const { register, handleSubmit, formState, reset } = useForm<
    z.infer<typeof schema>
  >({
    resolver: zodResolver(schema),
    defaultValues: { rating: "5", comment: "" },
  });
  const { errors } = formState;
  const onSubmit = handleSubmit((v) =>
    review.mutate(
      {
        order_id: orderId,
        rating: Number(v.rating),
        comment: v.comment || undefined,
      },
      {
        onSuccess: () => {
          toast.success(p.order.reviewSent);
          reset();
        },
      },
    ),
  );
  return (
    <FormSection title={p.order.reviewTitle}>
      <form onSubmit={onSubmit} noValidate className="space-y-4">
        <Field id="review-rating" label={p.order.rating}>
          <NativeSelect id="review-rating" {...register("rating")}>
            {["5", "4", "3", "2", "1"].map((r) => (
              <NativeSelectOption key={r} value={r}>
                {r}
              </NativeSelectOption>
            ))}
          </NativeSelect>
        </Field>
        <Field
          id="review-comment"
          label={p.order.comment}
          error={errors.comment?.message}
        >
          <Textarea
            {...describe("review-comment", errors.comment)}
            maxLength={1000}
            {...register("comment")}
          />
        </Field>
        <Submit
          busy={review.isPending}
          label={p.order.submitReview}
          busyLabel={p.common.sending}
        />
      </form>
    </FormSection>
  );
}

function OrderDetail({ order }: { order: OrderView }) {
  const t = useT();
  const p = t.platform;
  const fmt = useFmt();
  const navigate = useNavigate();
  const setOrder = useUi((s) => s.setOrder);
  const money = moneyView(order);
  const item = order.checkout.items[0];

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center gap-2">
        <Badge variant="secondary">
          <T>{t.state[order.state]}</T>
        </Badge>
        {item && (
          <span>
            {item.name} · {order.merchant_id}
          </span>
        )}
        <span>{fmt.gel(order.total)}</span>
      </div>

      {money && (
        <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-1 text-sm">
          <dt>
            <T>{p.order.held}</T>
          </dt>
          <dd>{fmt.gel(money.held)}</dd>
          {money.captured !== null && (
            <>
              <dt>
                <T>{p.order.captured}</T>
              </dt>
              <dd>{fmt.gel(money.captured)}</dd>
            </>
          )}
          {money.returned !== null && (
            <>
              <dt>
                <T>{p.order.returned}</T>
              </dt>
              <dd>{fmt.gel(money.returned)}</dd>
            </>
          )}
        </dl>
      )}

      <section className="space-y-2">
        <T as="h2" className="text-lg font-semibold">
          {p.order.timeline}
        </T>
        <ol className="space-y-1 text-sm">
          {timeline(order).map((s, i) => (
            <li
              key={`${s.state}-${i}`}
              aria-current={s.status === "current" ? "step" : undefined}
            >
              <T>{t.state[s.state]}</T>
              {s.at && (
                <span className="text-muted-foreground">
                  {" "}
                  · {fmt.day(s.at)}
                </span>
              )}
            </li>
          ))}
        </ol>
      </section>

      <div className="flex flex-wrap gap-2">
        <Button asChild variant="outline">
          <Link to={`/audit?order=${encodeURIComponent(order.order_id)}`}>
            <T>{p.order.evidence}</T>
          </Link>
        </Button>
        <Button
          variant="outline"
          onClick={() => {
            setOrder(order.order_id);
            navigate("/");
          }}
        >
          <T>{p.order.openInWorkspace}</T>
        </Button>
      </div>

      <DeliveryPanel key={order.order_id} order={order} />

      {has(DISPUTABLE_STATES, order.state) ? (
        <DisputeForm orderId={order.order_id} />
      ) : (
        <T as="p" className="text-sm text-muted-foreground">
          {p.order.disputeNotAllowed}
        </T>
      )}
      {has(REVIEWABLE_STATES, order.state) && (
        <ReviewForm orderId={order.order_id} />
      )}
    </div>
  );
}

export function OrderDetailPage() {
  const t = useT();
  const { id = "" } = useParams();
  const order = useOrder(id);
  return (
    <section aria-labelledby="order-title" className="space-y-4">
      <PageHeader
        id="order-title"
        title={fill(t.platform.order.title, { id })}
        lead={t.platform.orders.lead}
      />
      <Button asChild variant="link" className="px-0">
        <Link to="/orders">
          <T>{t.platform.common.back}</T>
        </Link>
      </Button>
      <QueryState query={order} rows={4}>
        {(o) => <OrderDetail order={o} />}
      </QueryState>
    </section>
  );
}
