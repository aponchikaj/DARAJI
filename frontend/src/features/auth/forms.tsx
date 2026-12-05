import { zodResolver } from "@hookform/resolvers/zod";
import { AlertCircle, MailCheck } from "lucide-react";
import { useMemo, useState } from "react";
import { useForm } from "react-hook-form";
import { Link, useLocation, useNavigate } from "react-router";
import { toast } from "sonner";
import type { z } from "zod";

import { Input } from "@/components/ui/input";
import { useLocale, useT } from "@/i18n";
import { T } from "@/i18n/t";
import { fill } from "@/lib/format";

import {
  sendReset,
  setPassword,
  signIn,
  signUp,
  type AuthErrorCode,
} from "./actions";
import { Field } from "./field";
import { clearFailures, mmss, recordFailure, useLockout } from "./lockout";
import { PasswordField } from "./password-field";
import {
  emailSchema,
  passwordSchema,
  signInSchema,
  signUpSchema,
} from "./schemas";
import { SubmitButton } from "./submit-button";

function FormError({ code }: { code: AuthErrorCode | null }) {
  const t = useT();
  if (!code) return null;
  return (
    <div
      role="alert"
      className="flex items-start gap-2 rounded-lg border border-destructive/30 border-l-4 border-l-destructive bg-destructive/5 px-3 py-2.5 text-sm text-destructive"
    >
      <AlertCircle className="mt-0.5 size-4 shrink-0" aria-hidden />
      <T>{t.auth.errors[code]}</T>
    </div>
  );
}

const describe = (id: string, err?: unknown) => ({
  "aria-invalid": err ? true : undefined,
  "aria-describedby": err ? `${id}-error` : undefined,
});

/** Where to go after auth: the page that sent the user here, else the account. */
function useNext(fallback = "/account") {
  const params = new URLSearchParams(useLocation().search); // router location: works in SSR tests too
  const next = params.get("next");
  return next && next.startsWith("/") && !next.startsWith("//")
    ? next
    : fallback;
}

export function SignInForm() {
  const { search } = useLocation();
  const t = useT();
  const navigate = useNavigate();
  const next = useNext();
  const lockLeft = useLockout();
  const [error, setError] = useState<AuthErrorCode | null>(null);
  const schema = useMemo(() => signInSchema(t), [t]);
  const { register, handleSubmit, watch, formState } = useForm<
    z.infer<typeof schema>
  >({
    resolver: zodResolver(schema),
    mode: "onTouched",
    defaultValues: { email: "", password: "" },
  });
  const { errors, isSubmitting } = formState;

  const onSubmit = handleSubmit(async ({ email, password }) => {
    setError(null);
    const r = await signIn(email, password);
    if (!r.ok) {
      if (r.code === "invalid_credentials") recordFailure();
      setError(r.code);
      return;
    }
    clearFailures();
    navigate(next, { replace: true });
  });

  const locked = lockLeft > 0;
  return (
    <form onSubmit={onSubmit} noValidate className="space-y-5">
      {locked ? (
        <div
          role="alert"
          className="rounded-lg border border-l-4 border-warning/40 border-l-warning bg-warning/5 px-3 py-2.5 text-sm text-warning"
        >
          <T>{fill(t.auth.lockout, { time: mmss(lockLeft) })}</T>
        </div>
      ) : (
        <FormError code={error} />
      )}
      <Field id="email" label={t.auth.email} error={errors.email?.message}>
        <Input
          id="email"
          type="email"
          autoComplete="email"
          inputMode="email"
          autoFocus
          placeholder={t.auth.emailPlaceholder}
          {...describe("email", errors.email)}
          {...register("email")}
        />
      </Field>
      <Field
        id="password"
        label={t.auth.password}
        error={errors.password?.message}
        aside={
          <Link
            to="/forgot-password"
            className="rounded text-sm text-muted-foreground underline-offset-4 hover:text-foreground hover:underline focus-visible:ring-3 focus-visible:ring-ring/50 focus-visible:outline-none"
          >
            <T>{t.auth.forgot}</T>
          </Link>
        }
      >
        <PasswordField
          id="password"
          autoComplete="current-password"
          value={watch("password")}
          {...describe("password", errors.password)}
          {...register("password")}
        />
      </Field>
      <SubmitButton
        busy={isSubmitting}
        disabled={locked}
        label={t.auth.signIn}
        busyLabel={t.auth.signingIn}
      />
      <p className="text-center text-sm text-muted-foreground">
        <T>{t.auth.noAccount}</T>{" "}
        <Link
          to={`/signup${search}`}
          className="font-medium text-foreground underline underline-offset-4"
        >
          <T>{t.auth.signUp}</T>
        </Link>
      </p>
    </form>
  );
}

export function SignUpForm() {
  const { search } = useLocation();
  const t = useT();
  const locale = useLocale();
  const navigate = useNavigate();
  const next = useNext();
  const [error, setError] = useState<AuthErrorCode | null>(null);
  const schema = useMemo(() => signUpSchema(t), [t]);
  const { register, handleSubmit, watch, formState } = useForm<
    z.infer<typeof schema>
  >({
    resolver: zodResolver(schema),
    mode: "onTouched",
    defaultValues: { full_name: "", email: "", password: "" },
  });
  const { errors, isSubmitting } = formState;

  const onSubmit = handleSubmit(async ({ full_name, email, password }) => {
    setError(null);
    const r = await signUp(email, password, { full_name, locale });
    if (!r.ok) return setError(r.code);
    toast.success(fill(t.auth.welcome, { name: full_name.split(" ")[0] }));
    navigate(next, { replace: true });
  });

  return (
    <form onSubmit={onSubmit} noValidate className="space-y-5">
      <FormError code={error} />
      <Field
        id="full_name"
        label={t.auth.name}
        error={errors.full_name?.message}
      >
        <Input
          id="full_name"
          autoComplete="name"
          autoFocus
          placeholder={t.auth.namePlaceholder}
          {...describe("full_name", errors.full_name)}
          {...register("full_name")}
        />
      </Field>
      <Field id="email" label={t.auth.email} error={errors.email?.message}>
        <Input
          id="email"
          type="email"
          autoComplete="email"
          inputMode="email"
          placeholder={t.auth.emailPlaceholder}
          {...describe("email", errors.email)}
          {...register("email")}
        />
      </Field>
      <Field
        id="password"
        label={t.auth.password}
        error={errors.password?.message}
      >
        <PasswordField
          id="password"
          coach
          autoComplete="new-password"
          value={watch("password")}
          {...describe("password", errors.password)}
          {...register("password")}
        />
      </Field>
      <SubmitButton
        busy={isSubmitting}
        label={t.auth.createAccount}
        busyLabel={t.auth.creating}
      />
      <T as="p" className="text-center text-xs text-muted-foreground">
        {t.auth.terms}
      </T>
      <p className="text-center text-sm text-muted-foreground">
        <T>{t.auth.haveAccount}</T>{" "}
        <Link
          to={`/login${search}`}
          className="font-medium text-foreground underline underline-offset-4"
        >
          <T>{t.auth.signIn}</T>
        </Link>
      </p>
    </form>
  );
}

export function ForgotForm() {
  const t = useT();
  const [sent, setSent] = useState(false);
  const [error, setError] = useState<AuthErrorCode | null>(null);
  const schema = useMemo(() => emailSchema(t), [t]);
  const { register, handleSubmit, formState } = useForm<z.infer<typeof schema>>(
    {
      resolver: zodResolver(schema),
      mode: "onTouched",
      defaultValues: { email: "" },
    },
  );
  const { errors, isSubmitting } = formState;

  if (sent)
    return (
      <div className="space-y-5" role="status">
        <div className="flex items-start gap-3 rounded-lg border border-l-4 border-success/30 border-l-success bg-success/5 p-4 text-sm">
          <MailCheck
            className="mt-0.5 size-5 shrink-0 text-success"
            aria-hidden
          />
          <div className="space-y-1">
            <T as="p">{t.auth.linkSent}</T>
            {import.meta.env.DEV && (
              <T as="p" className="text-muted-foreground">
                {t.auth.localMailHint}
              </T>
            )}
          </div>
        </div>
        <BackToSignIn />
      </div>
    );

  return (
    <form
      onSubmit={handleSubmit(async ({ email }) => {
        setError(null);
        const r = await sendReset(email);
        // never reveal whether the email has an account: only transport errors show
        if (
          !r.ok &&
          (r.code === "network" ||
            r.code === "unavailable" ||
            r.code === "rate_limited")
        )
          return setError(r.code);
        setSent(true);
      })}
      noValidate
      className="space-y-5"
    >
      <FormError code={error} />
      <Field id="email" label={t.auth.email} error={errors.email?.message}>
        <Input
          id="email"
          type="email"
          autoComplete="email"
          inputMode="email"
          autoFocus
          placeholder={t.auth.emailPlaceholder}
          {...describe("email", errors.email)}
          {...register("email")}
        />
      </Field>
      <SubmitButton
        busy={isSubmitting}
        label={t.auth.sendLink}
        busyLabel={t.auth.sending}
      />
      <BackToSignIn />
    </form>
  );
}

export function ResetForm({ hasSession }: { hasSession: boolean }) {
  const t = useT();
  const navigate = useNavigate();
  const [error, setError] = useState<AuthErrorCode | null>(null);
  const schema = useMemo(() => passwordSchema(t), [t]);
  const { register, handleSubmit, watch, formState } = useForm<
    z.infer<typeof schema>
  >({
    resolver: zodResolver(schema),
    mode: "onTouched",
    defaultValues: { password: "" },
  });
  const { errors, isSubmitting } = formState;

  if (!hasSession)
    return (
      <div className="space-y-5">
        <div
          role="alert"
          className="rounded-lg border border-l-4 border-warning/40 border-l-warning bg-warning/5 px-3 py-2.5 text-sm text-warning"
        >
          <T>{t.auth.resetNoSession}</T>
        </div>
        <Link
          to="/forgot-password"
          className="block text-center text-sm font-medium underline underline-offset-4"
        >
          <T>{t.auth.forgotTitle}</T>
        </Link>
      </div>
    );

  return (
    <form
      onSubmit={handleSubmit(async ({ password }) => {
        setError(null);
        const r = await setPassword(password);
        if (!r.ok) return setError(r.code);
        toast.success(t.auth.passwordSaved);
        navigate("/account", { replace: true });
      })}
      noValidate
      className="space-y-5"
    >
      <FormError code={error} />
      <Field
        id="password"
        label={t.auth.newPassword}
        error={errors.password?.message}
      >
        <PasswordField
          id="password"
          coach
          autoFocus
          autoComplete="new-password"
          value={watch("password")}
          {...describe("password", errors.password)}
          {...register("password")}
        />
      </Field>
      <SubmitButton
        busy={isSubmitting}
        label={t.auth.savePassword}
        busyLabel={t.auth.sending}
      />
    </form>
  );
}

function BackToSignIn() {
  const t = useT();
  return (
    <Link
      to="/login"
      className="block rounded text-center text-sm text-muted-foreground underline-offset-4 hover:text-foreground hover:underline"
    >
      <T>{t.auth.backToSignIn}</T>
    </Link>
  );
}
