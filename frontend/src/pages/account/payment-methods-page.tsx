import { zodResolver } from "@hookform/resolvers/zod";
import { useMemo } from "react";
import { useForm } from "react-hook-form";
import { toast } from "sonner";
import type { z } from "zod";

import { useMeMutation, usePaymentMethods } from "@/api/me.hooks";
import type { PaymentMethod } from "@/api/me.schemas";
import { PageHeader } from "@/components/page-header";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardAction, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import {
  NativeSelect,
  NativeSelectOption,
} from "@/components/ui/native-select";
import { Field, FormSection, Submit } from "@/features/platform/form";
import { describe } from "@/features/platform/format";
import { QueryState } from "@/features/platform/query-state";
import { cardSchema } from "@/features/platform/schemas";
import { useT } from "@/i18n";
import { T } from "@/i18n/t";
import { fill } from "@/lib/format";

const BRANDS = ["Visa", "Mastercard", "American Express"] as const;

function CardForm() {
  const t = useT();
  const c = t.platform.cards;
  const create = useMeMutation("createPaymentMethod");
  const schema = useMemo(() => cardSchema(t), [t]);
  const { register, handleSubmit, formState, reset } = useForm<
    z.infer<typeof schema>
  >({
    resolver: zodResolver(schema),
    defaultValues: { brand: "Visa", last4: "", exp_month: "", exp_year: "" },
  });
  const { errors } = formState;
  const onSubmit = handleSubmit((v) =>
    create.mutate(
      {
        brand: v.brand,
        last4: v.last4,
        exp_month: Number(v.exp_month),
        exp_year: Number(v.exp_year),
      },
      {
        onSuccess: () => {
          toast.success(t.platform.common.saved);
          reset();
        },
      },
    ),
  );
  return (
    <form
      onSubmit={onSubmit}
      noValidate
      className="max-w-md space-y-4"
      autoComplete="off"
    >
      <Field id="card-brand" label={c.brand}>
        <NativeSelect id="card-brand" {...register("brand")}>
          {BRANDS.map((b) => (
            <NativeSelectOption key={b} value={b}>
              {b}
            </NativeSelectOption>
          ))}
        </NativeSelect>
      </Field>
      {/* last 4 digits only: maxLength 4 makes pasting a full card number impossible */}
      <Field id="card-last4" label={c.last4} error={errors.last4?.message}>
        <Input
          inputMode="numeric"
          maxLength={4}
          autoComplete="off"
          {...describe("card-last4", errors.last4)}
          {...register("last4")}
        />
      </Field>
      <Field
        id="card-month"
        label={c.expMonth}
        error={errors.exp_month?.message}
      >
        <Input
          inputMode="numeric"
          maxLength={2}
          placeholder="MM"
          {...describe("card-month", errors.exp_month)}
          {...register("exp_month")}
        />
      </Field>
      <Field id="card-year" label={c.expYear} error={errors.exp_year?.message}>
        <Input
          inputMode="numeric"
          maxLength={4}
          placeholder="YYYY"
          {...describe("card-year", errors.exp_year)}
          {...register("exp_year")}
        />
      </Field>
      <Submit
        busy={create.isPending}
        label={t.platform.common.add}
        busyLabel={t.platform.common.saving}
      />
    </form>
  );
}

function Row({ method }: { method: PaymentMethod }) {
  const t = useT();
  const common = t.platform.common;
  const remove = useMeMutation("deletePaymentMethod");
  const makeDefault = useMeMutation("defaultPaymentMethod");
  const mm = String(method.exp_month).padStart(2, "0");
  const yy = String(method.exp_year).slice(-2);
  return (
    <Card>
      <CardHeader>
        <CardTitle className="flex flex-wrap items-center gap-2">
          <span>
            {method.brand} •••• {method.last4}
          </span>
          <T className="text-sm text-muted-foreground">
            {fill(t.platform.cards.expires, { mm, yy })}
          </T>
          {method.is_default && (
            <Badge variant="secondary">
              <T>{common.default}</T>
            </Badge>
          )}
        </CardTitle>
        <CardAction className="flex flex-wrap gap-2">
          {!method.is_default && (
            <Button
              size="sm"
              variant="outline"
              disabled={makeDefault.isPending}
              onClick={() => makeDefault.mutate(method.id)}
            >
              <T>{common.makeDefault}</T>
            </Button>
          )}
          <Button
            size="sm"
            variant="outline"
            disabled={remove.isPending}
            onClick={() => {
              if (window.confirm(common.confirmDelete))
                remove.mutate(method.id, {
                  onSuccess: () => toast.success(common.deleted),
                });
            }}
          >
            <T>{common.delete}</T>
          </Button>
        </CardAction>
      </CardHeader>
    </Card>
  );
}

export function PaymentMethodsPage() {
  const t = useT();
  const c = t.platform.cards;
  const list = usePaymentMethods();
  return (
    <section aria-labelledby="cards-title" className="space-y-6">
      <PageHeader id="cards-title" title={c.title} lead={c.lead} />
      <Alert>
        <AlertDescription>
          <T>{c.maskedNote}</T>
        </AlertDescription>
      </Alert>
      <QueryState
        query={list}
        empty={c.empty}
        isEmpty={(d) => d.items.length === 0}
      >
        {(d) => (
          <ul className="space-y-3">
            {d.items.map((m) => (
              <li key={m.id}>
                <Row method={m} />
              </li>
            ))}
          </ul>
        )}
      </QueryState>
      <FormSection title={c.addTitle}>
        <CardForm />
      </FormSection>
    </section>
  );
}
