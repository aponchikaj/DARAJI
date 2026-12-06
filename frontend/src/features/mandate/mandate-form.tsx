import { zodResolver } from "@hookform/resolvers/zod";
import { Loader2 } from "lucide-react";
import { useMemo, useState } from "react";
import { Controller, useForm } from "react-hook-form";

import { useCreateMandate } from "@/api/hooks";
import { Button } from "@/components/ui/button";
import {
  Card,
  CardContent,
  CardDescription,
  CardFooter,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import { Checkbox } from "@/components/ui/checkbox";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { useT } from "@/i18n";
import { T } from "@/i18n/t";

import { useCategoryOptions } from "./categories";
import {
  defaultMandateForm,
  makeMandateFormSchema,
  toTerms,
  type MandateForm as MandateFormValues,
} from "./mandate-form-schema";

function FieldError({ message }: { message?: string }) {
  if (!message) return null;
  return (
    <T as="p" className="text-sm text-destructive" role="alert">
      {message}
    </T>
  );
}

/** Fallback without the agent: the user sets the limits directly. */
export function MandateForm() {
  const t = useT();
  const [today] = useState(() => new Date());
  // the checkboxes offer only listed categories; ids are not re-checked here because the list can arrive after
  // the form's resolver is built (Policy P2 checks every purchase against the signed mandate anyway)
  const categories = useCategoryOptions();
  const schema = useMemo(
    () => makeMandateFormSchema(today, t.validation),
    [today, t],
  );
  const create = useCreateMandate();
  const {
    register,
    control,
    handleSubmit,
    formState: { errors },
  } = useForm<MandateFormValues>({
    resolver: zodResolver(schema),
    defaultValues: defaultMandateForm(today),
  });

  const num = { valueAsNumber: true } as const;

  return (
    <Card>
      <CardHeader>
        <CardTitle>
          <T as="h2">{t.mandate.formTitle}</T>
        </CardTitle>
        <CardDescription>
          <T>{t.mandate.formLead}</T>
        </CardDescription>
      </CardHeader>
      <form
        onSubmit={handleSubmit((v) => create.mutate(toTerms(v)))}
        noValidate
      >
        <CardContent className="grid gap-4 sm:grid-cols-2">
          <div className="space-y-1.5">
            <Label htmlFor="max_amount">
              <T>{t.mandate.maxAmount}</T>
            </Label>
            <Input
              id="max_amount"
              type="number"
              inputMode="decimal"
              step="1"
              aria-invalid={!!errors.max_amount}
              {...register("max_amount", num)}
            />
            <FieldError message={errors.max_amount?.message} />
          </div>

          <div className="space-y-1.5">
            <Label htmlFor="deadline">
              <T>{t.mandate.deadline}</T>
            </Label>
            <Input
              id="deadline"
              type="date"
              aria-invalid={!!errors.deadline}
              {...register("deadline")}
            />
            <FieldError message={errors.deadline?.message} />
          </div>

          <fieldset className="space-y-2 sm:col-span-2">
            <legend className="mb-1.5 text-sm font-medium">
              <T>{t.mandate.categories}</T>
            </legend>
            <Controller
              control={control}
              name="categories"
              render={({ field }) => (
                <div className="flex flex-wrap gap-4">
                  {categories.options.map(({ id: c }) => (
                    <Label
                      key={c}
                      className="flex items-center gap-2 font-normal"
                    >
                      <Checkbox
                        checked={field.value.includes(c)}
                        onCheckedChange={(on) =>
                          field.onChange(
                            on
                              ? [...field.value, c]
                              : field.value.filter((x) => x !== c),
                          )
                        }
                      />
                      <T>{categories.label(c)}</T>
                    </Label>
                  ))}
                </div>
              )}
            />
            <FieldError message={errors.categories?.message} />
          </fieldset>

          <div className="space-y-1.5">
            <Label htmlFor="auto_approve_limit">
              <T>{t.mandate.autoApprove}</T>
            </Label>
            <Input
              id="auto_approve_limit"
              type="number"
              inputMode="decimal"
              aria-invalid={!!errors.auto_approve_limit}
              aria-describedby="auto_approve_hint"
              {...register("auto_approve_limit", num)}
            />
            <T
              as="p"
              id="auto_approve_hint"
              className="text-xs text-muted-foreground"
            >
              {t.mandate.autoApproveHint}
            </T>
            <FieldError message={errors.auto_approve_limit?.message} />
          </div>

          <div className="space-y-1.5">
            <Label htmlFor="auto_refund_limit">
              <T>{t.mandate.autoRefund}</T>
            </Label>
            <Input
              id="auto_refund_limit"
              type="number"
              inputMode="decimal"
              aria-invalid={!!errors.auto_refund_limit}
              aria-describedby="auto_refund_hint"
              {...register("auto_refund_limit", num)}
            />
            <T
              as="p"
              id="auto_refund_hint"
              className="text-xs text-muted-foreground"
            >
              {t.mandate.autoRefundHint}
            </T>
            <FieldError message={errors.auto_refund_limit?.message} />
          </div>

          <div className="space-y-1.5 sm:col-span-2">
            <Label htmlFor="description_ka">
              <T>{t.mandate.description}</T>
            </Label>
            <Input
              id="description_ka"
              lang="ka"
              {...register("description_ka")}
            />
            <FieldError message={errors.description_ka?.message} />
          </div>

          <Controller
            control={control}
            name="require_cashback"
            render={({ field }) => (
              <Label className="flex items-center gap-2 font-normal sm:col-span-2">
                <Checkbox
                  checked={field.value}
                  onCheckedChange={(on) => field.onChange(on === true)}
                />
                <T>{t.mandate.cashback}</T>
              </Label>
            )}
          />
        </CardContent>
        <CardFooter className="mt-4">
          <Button type="submit" disabled={create.isPending}>
            {create.isPending && (
              <Loader2 className="animate-spin" aria-hidden />
            )}
            <T>{t.mandate.create}</T>
          </Button>
        </CardFooter>
      </form>
    </Card>
  );
}
