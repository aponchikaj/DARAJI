import { Check, Eye, EyeOff } from "lucide-react";
import { forwardRef, useState, type ComponentProps } from "react";

import { Input } from "@/components/ui/input";
import { useT } from "@/i18n";
import { T } from "@/i18n/t";
import { cn } from "@/lib/utils";

import { passwordChecks, passwordScore } from "./password";

type Props = ComponentProps<"input"> & { coach?: boolean; value?: string };

/** Password input with a show/hide toggle; `coach` adds the live checklist and a strength meter. */
export const PasswordField = forwardRef<HTMLInputElement, Props>(function PasswordField(
  { coach, value = "", className, ...rest },
  ref,
) {
  const t = useT();
  const [shown, setShown] = useState(false);
  const score = passwordScore(value);
  const labels = { length: t.auth.pwLength, long: t.auth.pwLong, mixed: t.auth.pwMixed };
  return (
    <div className="space-y-2">
      <div className="relative">
        <Input
          ref={ref}
          type={shown ? "text" : "password"}
          value={value}
          className={cn("pr-12", className)}
          {...rest}
        />
        <button
          type="button"
          onClick={() => setShown((s) => !s)}
          aria-label={shown ? t.auth.hidePassword : t.auth.showPassword}
          aria-pressed={shown}
          className="absolute inset-y-0 right-0 grid w-11 place-items-center rounded-r-lg text-muted-foreground transition-colors hover:text-foreground focus-visible:ring-3 focus-visible:ring-ring/50 focus-visible:outline-none"
        >
          {shown ? <EyeOff className="size-4" aria-hidden /> : <Eye className="size-4" aria-hidden />}
        </button>
      </div>
      {coach && (
        <div aria-live="polite" className="space-y-2">
          <div className="flex items-center gap-2">
            <div className="grid flex-1 grid-cols-3 gap-1" aria-hidden>
              {[1, 2, 3].map((i) => (
                <span
                  key={i}
                  className={cn(
                    "h-1 rounded-full bg-border transition-colors duration-300",
                    score >= i && (score === 1 ? "bg-warning" : "bg-success"),
                  )}
                />
              ))}
            </div>
            <T className="w-16 text-right text-xs text-muted-foreground">
              {t.auth.pwStrength[value ? score : 0]}
            </T>
          </div>
          <ul className="grid gap-1 text-xs sm:grid-cols-3">
            {passwordChecks(value).map((c) => (
              <li
                key={c.id}
                className={cn(
                  "flex items-center gap-1.5 transition-colors",
                  c.ok ? "text-success" : "text-muted-foreground",
                )}
              >
                <Check className={cn("size-3.5 transition-opacity", c.ok ? "opacity-100" : "opacity-30")} aria-hidden />
                <T>{labels[c.id]}</T>
              </li>
            ))}
          </ul>
        </div>
      )}
    </div>
  );
});
