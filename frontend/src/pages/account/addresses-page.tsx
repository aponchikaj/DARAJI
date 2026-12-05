import { zodResolver } from "@hookform/resolvers/zod";
import { useMemo, useState } from "react";
import { useForm } from "react-hook-form";
import { toast } from "sonner";
import type { z } from "zod";

import { useAddresses, useMeMutation } from "@/api/me.hooks";
import type { Address, AddressInput, AddressPatch } from "@/api/me.schemas";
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
import { Input } from "@/components/ui/input";
import { Field, FormSection, Submit } from "@/features/platform/form";
import { describe } from "@/features/platform/format";
import { QueryState } from "@/features/platform/query-state";
import { addressSchema, LIMITS } from "@/features/platform/schemas";
import { useT } from "@/i18n";
import { T } from "@/i18n/t";

type Values = {
  label: string;
  recipient: string;
  phone: string;
  city: string;
  line1: string;
  line2: string;
  postal_code: string;
};
const FIELDS = [
  "label",
  "recipient",
  "phone",
  "city",
  "line1",
  "line2",
  "postal_code",
] as const;

const MAX: Record<(typeof FIELDS)[number], number> = {
  label: LIMITS.addressLabel,
  recipient: LIMITS.addressRecipient,
  phone: 32,
  city: LIMITS.addressCity,
  line1: LIMITS.addressLine,
  line2: LIMITS.addressLine,
  postal_code: 10,
};

function toValues(a?: Address): Values {
  return {
    label: a?.label ?? "",
    recipient: a?.recipient ?? "",
    phone: a?.phone ?? "",
    city: a?.city ?? "",
    line1: a?.line1 ?? "",
    line2: a?.line2 ?? "",
    postal_code: a?.postal_code ?? "",
  };
}

/** Empty optional fields are left out of the request. */
function toInput(v: Values): AddressInput {
  return {
    recipient: v.recipient,
    city: v.city,
    line1: v.line1,
    ...(v.label && { label: v.label }),
    ...(v.phone && { phone: v.phone }),
    ...(v.line2 && { line2: v.line2 }),
    ...(v.postal_code && { postal_code: v.postal_code }),
  };
}

/** Edit: every field is sent, an emptied optional one as null (cleared). */
function toPatch(v: Values): AddressPatch {
  const opt = (s: string) => s || null;
  return {
    recipient: v.recipient,
    city: v.city,
    line1: v.line1,
    label: opt(v.label),
    phone: opt(v.phone),
    line2: opt(v.line2),
    postal_code: opt(v.postal_code),
  };
}

function AddressForm({
  address,
  onDone,
}: {
  address?: Address;
  onDone?: () => void;
}) {
  const t = useT();
  const a = t.platform.addresses;
  const create = useMeMutation("createAddress");
  const update = useMeMutation("updateAddress");
  const schema = useMemo(() => addressSchema(t), [t]);
  const prefix = address ? `addr-${address.id}` : "addr-new";
  const { register, handleSubmit, formState, reset } = useForm<
    z.infer<typeof schema>
  >({
    resolver: zodResolver(schema),
    defaultValues: toValues(address),
  });
  const { errors } = formState;
  const labels: Record<(typeof FIELDS)[number], string> = {
    label: a.label,
    recipient: a.recipient,
    phone: a.phone,
    city: a.city,
    line1: a.line1,
    line2: a.line2,
    postal_code: a.postal,
  };
  const done = () => {
    toast.success(t.platform.common.saved);
    if (!address) reset(toValues());
    onDone?.();
  };
  const onSubmit = handleSubmit((v) =>
    address
      ? update.mutate(
          { id: address.id, patch: toPatch(v) },
          { onSuccess: done },
        )
      : create.mutate(toInput(v), { onSuccess: done }),
  );
  return (
    <form onSubmit={onSubmit} noValidate className="max-w-xl space-y-4">
      {FIELDS.map((f) => (
        <Field
          key={f}
          id={`${prefix}-${f}`}
          label={labels[f]}
          error={errors[f]?.message}
        >
          <Input
            maxLength={MAX[f]}
            {...describe(`${prefix}-${f}`, errors[f])}
            {...register(f)}
          />
        </Field>
      ))}
      <Submit
        busy={create.isPending || update.isPending}
        label={t.platform.common.save}
        busyLabel={t.platform.common.saving}
      />
    </form>
  );
}

function Row({ address }: { address: Address }) {
  const t = useT();
  const c = t.platform.common;
  const [editing, setEditing] = useState(false);
  const remove = useMeMutation("deleteAddress");
  const makeDefault = useMeMutation("defaultAddress");
  return (
    <Card>
      <CardHeader>
        <CardTitle className="flex items-center gap-2">
          <span>{address.label || address.recipient}</span>
          {address.is_default && (
            <Badge variant="secondary">
              <T>{c.default}</T>
            </Badge>
          )}
        </CardTitle>
        <CardAction className="flex flex-wrap gap-2">
          {!address.is_default && (
            <Button
              size="sm"
              variant="outline"
              disabled={makeDefault.isPending}
              onClick={() => makeDefault.mutate(address.id)}
            >
              <T>{c.makeDefault}</T>
            </Button>
          )}
          <Button
            size="sm"
            variant="outline"
            aria-expanded={editing}
            onClick={() => setEditing((e) => !e)}
          >
            <T>{c.edit}</T>
          </Button>
          <Button
            size="sm"
            variant="outline"
            disabled={remove.isPending}
            onClick={() => {
              if (window.confirm(c.confirmDelete))
                remove.mutate(address.id, {
                  onSuccess: () => toast.success(c.deleted),
                });
            }}
          >
            <T>{c.delete}</T>
          </Button>
        </CardAction>
      </CardHeader>
      <CardContent className="space-y-1 text-sm">
        <p>
          {address.recipient}
          {address.phone ? ` · ${address.phone}` : ""}
        </p>
        <p>
          {[address.line1, address.line2, address.city, address.postal_code]
            .filter(Boolean)
            .join(", ")}
        </p>
        {editing && (
          <AddressForm address={address} onDone={() => setEditing(false)} />
        )}
      </CardContent>
    </Card>
  );
}

export function AddressesPage() {
  const t = useT();
  const a = t.platform.addresses;
  const list = useAddresses();
  return (
    <section aria-labelledby="addresses-title" className="space-y-6">
      <PageHeader id="addresses-title" title={a.title} lead={a.lead} />
      <QueryState
        query={list}
        empty={a.empty}
        isEmpty={(d) => d.items.length === 0}
      >
        {(d) => (
          <ul className="space-y-3">
            {d.items.map((x) => (
              <li key={x.id}>
                <Row address={x} />
              </li>
            ))}
          </ul>
        )}
      </QueryState>
      <FormSection title={a.addTitle}>
        <AddressForm />
      </FormSection>
    </section>
  );
}
