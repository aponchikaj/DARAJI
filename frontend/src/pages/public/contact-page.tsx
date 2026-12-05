import { zodResolver } from "@hookform/resolvers/zod";
import { useMemo } from "react";
import { useForm } from "react-hook-form";
import { toast } from "sonner";
import type { z } from "zod";

import { useMeMutation } from "@/api/me.hooks";
import { PageHeader } from "@/components/page-header";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import { useAuth } from "@/features/auth/session";
import { Field, Submit } from "@/features/platform/form";
import { describe } from "@/features/platform/format";
import { contactSchema, LIMITS } from "@/features/platform/schemas";
import { useT } from "@/i18n";
import { T } from "@/i18n/t";

export function ContactPage() {
  const t = useT();
  const c = t.platform.contact;
  const signedIn = useAuth((s) => s.status === "signedIn");
  const email = useAuth((s) => s.user?.email ?? "");
  const contact = useMeMutation("contact");
  const ticket = useMeMutation("createTicket");
  const schema = useMemo(() => contactSchema(t, !signedIn), [t, signedIn]);
  const { register, handleSubmit, formState, reset } = useForm<
    z.infer<typeof schema>
  >({
    resolver: zodResolver(schema),
    defaultValues: { email, subject: "", body: "" },
  });
  const { errors } = formState;
  const done = () => {
    toast.success(c.sent);
    reset({ email, subject: "", body: "" });
  };
  // signed in: the message becomes a support ticket the user can follow on /support
  const onSubmit = handleSubmit((v) =>
    signedIn
      ? ticket.mutate(
          { subject: v.subject, category: "other", body: v.body },
          { onSuccess: done },
        )
      : contact.mutate(
          { email: v.email, subject: v.subject, body: v.body },
          { onSuccess: done },
        ),
  );
  return (
    <section aria-labelledby="contact-title" className="space-y-4">
      <PageHeader id="contact-title" title={c.title} lead={c.lead} />
      {signedIn && (
        <T as="p" className="text-sm text-muted-foreground">
          {c.signedInLead}
        </T>
      )}
      <form onSubmit={onSubmit} noValidate className="max-w-xl space-y-4">
        {!signedIn && (
          <Field
            id="contact-email"
            label={c.email}
            error={errors.email?.message}
          >
            <Input
              type="email"
              autoComplete="email"
              {...describe("contact-email", errors.email)}
              {...register("email")}
            />
          </Field>
        )}
        <Field
          id="contact-subject"
          label={c.subject}
          error={errors.subject?.message}
        >
          <Input
            maxLength={LIMITS.ticketSubject}
            {...describe("contact-subject", errors.subject)}
            {...register("subject")}
          />
        </Field>
        <Field id="contact-body" label={c.body} error={errors.body?.message}>
          <Textarea
            rows={6}
            maxLength={LIMITS.ticketBody}
            {...describe("contact-body", errors.body)}
            {...register("body")}
          />
        </Field>
        <Submit
          busy={contact.isPending || ticket.isPending}
          label={t.platform.common.send}
          busyLabel={t.platform.common.sending}
        />
      </form>
    </section>
  );
}
