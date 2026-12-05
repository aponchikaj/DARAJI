// Functional auth pages (/login, /signup, /forgot-password, /reset-password) around the auth forms.
// Layout is minimal on purpose: the design session styles these later.
import type { ReactNode } from "react";
import { Link } from "react-router";

import {
  ForgotForm,
  ResetForm,
  SignInForm,
  SignUpForm,
} from "@/features/auth/forms";
import { useAuth } from "@/features/auth/session";
import { Skeleton } from "@/components/ui/skeleton";
import { useT } from "@/i18n";
import { T } from "@/i18n/t";

function AuthShell({
  title,
  lead,
  children,
  footer,
}: {
  title: string;
  lead: string;
  children: ReactNode;
  footer?: ReactNode;
}) {
  return (
    <section className="mx-auto max-w-md space-y-6 py-10">
      <div className="space-y-1">
        <T as="h1" className="text-2xl font-semibold">
          {title}
        </T>
        <T as="p" className="text-muted-foreground">
          {lead}
        </T>
      </div>
      {children}
      {footer ? <div className="text-sm">{footer}</div> : null}
    </section>
  );
}

/** Accounts need Supabase; without it the forms cannot work, so say so instead of rendering them. */
function Unavailable() {
  const t = useT();
  return (
    <p role="alert" className="text-destructive">
      <T>{t.auth.errors.unavailable}</T>
    </p>
  );
}

export function LoginPage() {
  const t = useT();
  const status = useAuth((s) => s.status);
  return (
    <AuthShell title={t.auth.signInTitle} lead={t.auth.signInLead}>
      {status === "unavailable" ? <Unavailable /> : <SignInForm />}
    </AuthShell>
  );
}

export function SignupPage() {
  const t = useT();
  const status = useAuth((s) => s.status);
  return (
    <AuthShell title={t.auth.signUpTitle} lead={t.auth.signUpLead}>
      {status === "unavailable" ? <Unavailable /> : <SignUpForm />}
    </AuthShell>
  );
}

export function ForgotPasswordPage() {
  const t = useT();
  const status = useAuth((s) => s.status);
  return (
    <AuthShell
      title={t.auth.forgotTitle}
      lead={t.auth.forgotLead}
      footer={
        <Link to="/login" className="underline">
          <T>{t.auth.backToSignIn}</T>
        </Link>
      }
    >
      {status === "unavailable" ? <Unavailable /> : <ForgotForm />}
    </AuthShell>
  );
}

/** The emailed link signs the user in (Supabase reads the token from the URL); then a new password is set. */
export function ResetPasswordPage() {
  const t = useT();
  const status = useAuth((s) => s.status);
  return (
    <AuthShell title={t.auth.resetTitle} lead={t.auth.resetLead}>
      {status === "unavailable" ? (
        <Unavailable />
      ) : status === "loading" ? (
        <Skeleton className="h-40 w-full" />
      ) : (
        <ResetForm hasSession={status === "signedIn"} />
      )}
    </AuthShell>
  );
}
