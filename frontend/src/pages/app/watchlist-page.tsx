import { zodResolver } from "@hookform/resolvers/zod";
import { useMemo, useState } from "react";
import { useForm } from "react-hook-form";
import { toast } from "sonner";
import type { z } from "zod";

import { useMeMutation, useMerchants, useWatchlist } from "@/api/me.hooks";
import type { WatchItem } from "@/api/me.schemas";
import { PageHeader } from "@/components/page-header";
import { Button } from "@/components/ui/button";
import {
  Card,
  CardAction,
  CardContent,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import {
  NativeSelect,
  NativeSelectOption,
} from "@/components/ui/native-select";
import { Field, FormSection, Submit } from "@/features/platform/form";
import { describe, useFmt } from "@/features/platform/format";
import { QueryState } from "@/features/platform/query-state";
import {
  parseMoney,
  targetSchema,
  watchSchema,
} from "@/features/platform/schemas";
import { useT } from "@/i18n";
import { T } from "@/i18n/t";

function AddForm() {
  const t = useT();
  const w = t.platform.watchlist;
  const merchants = useMerchants();
  const add = useMeMutation("addWatch");
  const schema = useMemo(() => watchSchema(t), [t]);
  const { register, handleSubmit, formState, reset } = useForm<
    z.infer<typeof schema>
  >({
    resolver: zodResolver(schema),
    defaultValues: { merchant_id: "", product_id: "", target_price: "" },
  });
  const { errors } = formState;
  const onSubmit = handleSubmit((v) =>
    add.mutate(
      {
        merchant_id: v.merchant_id,
        product_id: v.product_id,
        target_price: parseMoney(v.target_price),
      },
      {
        onSuccess: () => {
          toast.success(w.added);
          reset();
        },
      },
    ),
  );
  return (
    <FormSection title={w.addTitle}>
      <form onSubmit={onSubmit} noValidate className="space-y-4">
        <Field
          id="watch-merchant"
          label={w.merchant}
          error={errors.merchant_id?.message}
        >
          <NativeSelect
            {...describe("watch-merchant", errors.merchant_id)}
            {...register("merchant_id")}
          >
            <NativeSelectOption value="">—</NativeSelectOption>
            {merchants.data?.items.map((m) => (
              <NativeSelectOption key={m.merchant_id} value={m.merchant_id}>
                {m.name}
              </NativeSelectOption>
            ))}
          </NativeSelect>
        </Field>
        <Field
          id="watch-product"
          label={w.product}
          hint={w.productHint}
          error={errors.product_id?.message}
        >
          <Input
            {...describe("watch-product", errors.product_id)}
            {...register("product_id")}
          />
        </Field>
        <Field
          id="watch-target"
          label={w.target}
          hint={w.targetHint}
          error={errors.target_price?.message}
        >
          <Input
            inputMode="decimal"
            {...describe("watch-target", errors.target_price)}
            {...register("target_price")}
          />
        </Field>
        <Submit
          busy={add.isPending}
          label={t.platform.common.add}
          busyLabel={t.platform.common.saving}
        />
      </form>
    </FormSection>
  );
}

function TargetForm({ item }: { item: WatchItem }) {
  const t = useT();
  const update = useMeMutation("updateWatch");
  const schema = useMemo(() => targetSchema(t), [t]);
  const id = `target-${item.id}`;
  const { register, handleSubmit, formState } = useForm<z.infer<typeof schema>>(
    {
      resolver: zodResolver(schema),
      defaultValues: {
        target_price:
          item.target_price === null ? "" : String(item.target_price),
      },
    },
  );
  const { errors } = formState;
  return (
    <form
      noValidate
      className="flex flex-wrap items-end gap-2"
      onSubmit={handleSubmit((v) =>
        update.mutate(
          { id: item.id, target_price: parseMoney(v.target_price) },
          { onSuccess: () => toast.success(t.platform.common.saved) },
        ),
      )}
    >
      <Field
        id={id}
        label={t.platform.watchlist.target}
        error={errors.target_price?.message}
      >
        <Input
          inputMode="decimal"
          {...describe(id, errors.target_price)}
          {...register("target_price")}
        />
      </Field>
      <Submit
        busy={update.isPending}
        label={t.platform.common.save}
        busyLabel={t.platform.common.saving}
      />
    </form>
  );
}

function Row({ item }: { item: WatchItem }) {
  const t = useT();
  const w = t.platform.watchlist;
  const fmt = useFmt();
  const remove = useMeMutation("deleteWatch");
  const [editing, setEditing] = useState(false);
  return (
    <Card>
      <CardHeader>
        <CardTitle>{item.title}</CardTitle>
        <CardAction className="flex gap-2">
          <Button
            size="sm"
            variant="outline"
            aria-expanded={editing}
            onClick={() => setEditing((e) => !e)}
          >
            <T>{t.platform.common.edit}</T>
          </Button>
          <Button
            size="sm"
            variant="outline"
            disabled={remove.isPending}
            onClick={() =>
              remove.mutate(item.id, {
                onSuccess: () => toast.success(t.platform.common.deleted),
              })
            }
          >
            <T>{t.platform.common.delete}</T>
          </Button>
        </CardAction>
      </CardHeader>
      <CardContent className="space-y-2 text-sm">
        <p className="text-muted-foreground">
          {item.merchant_id} · {item.product_id}
        </p>
        <p>
          <T>{w.target}</T>:{" "}
          {item.target_price === null ? (
            <T>{w.noTarget}</T>
          ) : (
            fmt.gel(item.target_price)
          )}
        </p>
        <p>
          <T>{w.last}</T>:{" "}
          {item.last_price === null ? "—" : fmt.gel(item.last_price)}
        </p>
        {item.notified_at && (
          <p>
            <T>{w.notified}</T>: {fmt.day(item.notified_at)}
          </p>
        )}
        {editing && <TargetForm item={item} />}
      </CardContent>
    </Card>
  );
}

export function WatchlistPage() {
  const t = useT();
  const w = t.platform.watchlist;
  const list = useWatchlist();
  return (
    <section aria-labelledby="watchlist-title" className="space-y-6">
      <PageHeader id="watchlist-title" title={w.title} lead={w.lead} />
      <QueryState
        query={list}
        empty={w.empty}
        isEmpty={(d) => d.items.length === 0}
      >
        {(d) => (
          <ul className="space-y-3">
            {d.items.map((item) => (
              <li key={item.id}>
                <Row item={item} />
              </li>
            ))}
          </ul>
        )}
      </QueryState>
      <AddForm />
    </section>
  );
}
