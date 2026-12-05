// /account and /account/settings: profile, agent limits, sign out, links to the account pages.
// The profile and limits are stored by the backend (PATCH /api/me); the role is shown, never edited here.
import { zodResolver } from "@hookform/resolvers/zod";
import { useEffect } from "react";
import { useForm } from "react-hook-form";
import { Link, useNavigate } from "react-router";
import { toast } from "sonner";
import { z } from "zod";

import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { NativeSelect } from "@/components/ui/native-select";
import { signOut } from "@/features/auth/actions";
import { Field, FormSection, Submit } from "@/features/platform/form";
import { appLinks } from "@/features/platform/nav";
import { QueryState } from "@/features/platform/query-state";
import { useMe, useMeMutation } from "@/api/me.hooks";
import type { Me } from "@/api/me.schemas";
import { useT } from "@/i18n";
import { T } from "@/i18n/t";

const LIMIT = z.coerce.number().min(0).max(100_000);
const schema = z
  .object({
    full_name: z.string().trim().max(120),
    locale: z.enum(["ka", "en"]),
    default_max_amount: LIMIT,
    default_auto_approve_limit: LIMIT,
    default_auto_refund_limit: LIMIT,
  })
  .refine((v) => v.default_auto_approve_limit <= v.default_max_amount, {
    path: ["default_auto_approve_limit"],
  });
type FormIn = z.input<typeof schema>;
type FormOut = z.output<typeof schema>;

function defaults(me: Me): FormIn {
  return {
    full_name: me.full_name ?? "",
    locale: me.locale,
    default_max_amount: me.default_max_amount ?? 1500,
    default_auto_approve_limit: me.default_auto_approve_limit ?? 300,
    default_auto_refund_limit: me.default_auto_refund_limit ?? 500,
  };
}

function ProfileForm({ me }: { me: Me }) {
  const t = useT();
  const a = t.account;
  const update = useMeMutation("updateMe");
  const form = useForm<FormIn, unknown, FormOut>({
    resolver: zodResolver(schema),
    defaultValues: defaults(me),
  });
  const { register, handleSubmit, formState, reset } = form;
  useEffect(() => reset(defaults(me)), [me, reset]);
  const err = (k: keyof FormIn) =>
    formState.errors[k] ? a.badLimit : undefined;

  const onSubmit = handleSubmit((v) =>
    update.mutate(v, { onSuccess: () => toast.success(a.saved) }),
  );
  return (
    <form onSubmit={onSubmit} className="space-y-4" noValidate>
      <FormSection title={a.profile}>
        <Field id="full_name" label={t.auth.name}>
          <Input
            id="full_name"
            autoComplete="name"
            {...register("full_name")}
          />
        </Field>
        <Field id="locale" label={a.language}>
          <NativeSelect id="locale" {...register("locale")}>
            <option value="ka">ქართული</option>
            <option value="en">English</option>
          </NativeSelect>
        </Field>
      </FormSection>
      <FormSection title={a.limits}>
        <T as="p" className="text-sm text-muted-foreground">
          {a.limitsLead}
        </T>
        {(
          [
            ["default_max_amount", a.maxAmount],
            ["default_auto_approve_limit", a.autoApprove],
            ["default_auto_refund_limit", a.autoRefund],
          ] as const
        ).map(([name, label]) => (
          <Field
            key={name}
            id={name}
            label={`${label} (${a.gel})`}
            hint={a.limitHint}
            error={err(name)}
          >
            <Input
              id={name}
              type="number"
              inputMode="decimal"
              min={0}
              max={100000}
              {...register(name)}
            />
          </Field>
        ))}
      </FormSection>
      <Submit busy={update.isPending} label={a.save} busyLabel={a.saving} />
    </form>
  );
}

export function AccountPage() {
  const t = useT();
  const a = t.account;
  const me = useMe();
  const navigate = useNavigate();
  return (
    <section className="mx-auto max-w-2xl space-y-8 py-8">
      <T as="h1" className="text-2xl font-semibold">
        {a.title}
      </T>
      <QueryState query={me}>
        {(profile) => (
          <>
            <p className="text-sm text-muted-foreground">
              {profile.email} ·{" "}
              <T>{profile.role === "operator" ? a.roleOperator : a.roleUser}</T>
            </p>
            <ProfileForm me={profile} />
          </>
        )}
      </QueryState>
      <FormSection title={a.settings}>
        <ul className="list-disc space-y-1 pl-5">
          {appLinks(t).map((l) => (
            <li key={l.to}>
              <Link to={l.to} className="underline">
                <T>{l.label}</T>
              </Link>
            </li>
          ))}
          <li>
            <Link to="/reset-password" className="underline">
              <T>{a.changePassword}</T>
            </Link>
          </li>
        </ul>
      </FormSection>
      <FormSection title={a.danger}>
        <Button
          variant="outline"
          onClick={() => {
            void signOut().then(() => navigate("/", { replace: true }));
          }}
        >
          <T>{a.signOutEverywhere}</T>
        </Button>
      </FormSection>
    </section>
  );
}
