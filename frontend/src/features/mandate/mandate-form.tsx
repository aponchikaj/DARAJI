import { zodResolver } from "@hookform/resolvers/zod";
import { Loader2 } from "lucide-react";
import { useMemo } from "react";
import { Controller, useForm } from "react-hook-form";

import { useCreateMandate } from "@/api/hooks";
import { Ka } from "@/components/ka";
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
import { S } from "@/lib/strings";

import {
  CATEGORIES,
  defaultMandateForm,
  makeMandateFormSchema,
  toTerms,
  type MandateForm as MandateFormValues,
} from "./mandate-form-schema";

function FieldError({ message }: { message?: string }) {
  if (!message) return null;
  return (
    <Ka as="p" className="text-sm text-destructive" role="alert">
      {message}
    </Ka>
  );
}

/** Fallback without the agent: the user sets the limits directly. */
export function MandateForm() {
  const today = useMemo(() => new Date(), []);
  const create = useCreateMandate();
  const {
    register,
    control,
    handleSubmit,
    formState: { errors },
  } = useForm<MandateFormValues>({
    resolver: zodResolver(makeMandateFormSchema(today)),
    defaultValues: defaultMandateForm(today),
  });

  const num = { valueAsNumber: true } as const;

  return (
    <Card>
      <CardHeader>
        <CardTitle>
          <Ka as="h2">{S.mandate.formTitle}</Ka>
        </CardTitle>
        <CardDescription>
          <Ka>{S.mandate.formLead}</Ka>
        </CardDescription>
      </CardHeader>
      <form
        onSubmit={handleSubmit((v) => create.mutate(toTerms(v)))}
        noValidate
      >
        <CardContent className="grid gap-4 sm:grid-cols-2">
          <div className="space-y-1.5">
            <Label htmlFor="max_amount">
              <Ka>{S.mandate.maxAmount}</Ka>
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
              <Ka>{S.mandate.deadline}</Ka>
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
              <Ka>{S.mandate.categories}</Ka>
            </legend>
            <Controller
              control={control}
              name="categories"
              render={({ field }) => (
                <div className="flex flex-wrap gap-4">
                  {CATEGORIES.map((c) => (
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
                      <Ka>{S.category[c] ?? c}</Ka>
                    </Label>
                  ))}
                </div>
              )}
            />
            <FieldError message={errors.categories?.message} />
          </fieldset>

          <div className="space-y-1.5">
            <Label htmlFor="auto_approve_limit">
              <Ka>{S.mandate.autoApprove}</Ka>
            </Label>
            <Input
              id="auto_approve_limit"
              type="number"
              inputMode="decimal"
              aria-invalid={!!errors.auto_approve_limit}
              aria-describedby="auto_approve_hint"
              {...register("auto_approve_limit", num)}
            />
            <Ka
              as="p"
              id="auto_approve_hint"
              className="text-xs text-muted-foreground"
            >
              {S.mandate.autoApproveHint}
            </Ka>
            <FieldError message={errors.auto_approve_limit?.message} />
          </div>

          <div className="space-y-1.5">
            <Label htmlFor="auto_refund_limit">
              <Ka>{S.mandate.autoRefund}</Ka>
            </Label>
            <Input
              id="auto_refund_limit"
              type="number"
              inputMode="decimal"
              aria-invalid={!!errors.auto_refund_limit}
              aria-describedby="auto_refund_hint"
              {...register("auto_refund_limit", num)}
            />
            <Ka
              as="p"
              id="auto_refund_hint"
              className="text-xs text-muted-foreground"
            >
              {S.mandate.autoRefundHint}
            </Ka>
            <FieldError message={errors.auto_refund_limit?.message} />
          </div>

          <div className="space-y-1.5 sm:col-span-2">
            <Label htmlFor="description_ka">
              <Ka>{S.mandate.description}</Ka>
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
                <Ka>{S.mandate.cashback}</Ka>
              </Label>
            )}
          />
        </CardContent>
        <CardFooter className="mt-4">
          <Button type="submit" disabled={create.isPending}>
            {create.isPending && (
              <Loader2 className="animate-spin" aria-hidden />
            )}
            <Ka>{S.mandate.create}</Ka>
          </Button>
        </CardFooter>
      </form>
    </Card>
  );
}
