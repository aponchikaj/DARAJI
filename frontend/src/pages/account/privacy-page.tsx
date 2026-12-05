import { useMutation } from "@tanstack/react-query";
import { toast } from "sonner";

import { ApiError } from "@/api/client";
import { meApi } from "@/api/me";
import { useConsents, useMeMutation } from "@/api/me.hooks";
import { CONSENT_KINDS } from "@/api/me.schemas";
import { PageHeader } from "@/components/page-header";
import { Ka } from "@/components/ka";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Checkbox } from "@/components/ui/checkbox";
import { Label } from "@/components/ui/label";
import { downloadJson, latestConsent } from "@/features/platform/helpers";
import { ErrorState, QueryState } from "@/features/platform/query-state";
import { useT } from "@/i18n";
import { T } from "@/i18n/t";

function Consents() {
  const t = useT();
  const p = t.platform.privacy;
  const consents = useConsents();
  const set = useMeMutation("setConsent");
  return (
    <Card>
      <CardHeader>
        <CardTitle>
          <T as="h2">{p.consentsTitle}</T>
        </CardTitle>
      </CardHeader>
      <CardContent className="space-y-3">
        <T as="p" className="text-sm text-muted-foreground">
          {p.consentsLead}
        </T>
        <QueryState query={consents} rows={1}>
          {(d) => (
            <ul className="space-y-2">
              {CONSENT_KINDS.map((kind) => {
                const on = latestConsent(d.items, kind);
                const id = `consent-${kind}`;
                return (
                  <li key={kind} className="flex items-center gap-2">
                    <Checkbox
                      id={id}
                      checked={on}
                      disabled={set.isPending}
                      onCheckedChange={(v) =>
                        set.mutate(
                          { kind, granted: v === true },
                          {
                            onSuccess: () =>
                              toast.success(t.platform.common.saved),
                          },
                        )
                      }
                    />
                    <Label htmlFor={id}>
                      <T>{p.consent[kind]}</T>
                    </Label>
                  </li>
                );
              })}
            </ul>
          )}
        </QueryState>
      </CardContent>
    </Card>
  );
}

export function PrivacyPage() {
  const t = useT();
  const p = t.platform.privacy;
  const exportData = useMutation({
    mutationKey: ["platform", "export"],
    mutationFn: meApi.exportData,
    meta: { silent: true },
    onSuccess: (data) => {
      downloadJson(
        data,
        `daraji-export-${new Date().toISOString().slice(0, 10)}.json`,
      );
      toast.success(p.exported);
    },
  });
  const del = useMeMutation("requestDelete");
  const blocked =
    del.error instanceof ApiError && del.error.status === 409
      ? del.error.message
      : null;

  return (
    <section aria-labelledby="privacy-title" className="space-y-6">
      <PageHeader id="privacy-title" title={p.title} lead={p.lead} />
      <Consents />
      <Card>
        <CardHeader>
          <CardTitle>
            <T as="h2">{p.exportTitle}</T>
          </CardTitle>
        </CardHeader>
        <CardContent className="space-y-3">
          <T as="p" className="text-sm text-muted-foreground">
            {p.exportLead}
          </T>
          {exportData.error && <ErrorState error={exportData.error} />}
          <Button
            variant="outline"
            disabled={exportData.isPending}
            onClick={() => exportData.mutate()}
          >
            <T>{p.export}</T>
          </Button>
        </CardContent>
      </Card>
      <Card>
        <CardHeader>
          <CardTitle>
            <T as="h2">{p.deleteTitle}</T>
          </CardTitle>
        </CardHeader>
        <CardContent className="space-y-3">
          <T as="p" className="text-sm text-muted-foreground">
            {p.deleteLead}
          </T>
          {blocked && (
            <div role="alert" className="space-y-1">
              <T as="p" className="text-sm text-destructive">
                {p.deleteBlocked}
              </T>
              <Ka as="p" className="text-sm text-destructive">
                {blocked}
              </Ka>
            </div>
          )}
          {del.isSuccess ? (
            <T as="p" role="status">
              {p.deleteRequested}
            </T>
          ) : (
            <Button
              variant="destructive"
              disabled={del.isPending}
              onClick={() => {
                if (window.confirm(p.deleteConfirm))
                  del.mutate(undefined, {
                    onSuccess: () => toast.success(p.deleteRequested),
                  });
              }}
            >
              <T>{p.delete}</T>
            </Button>
          )}
        </CardContent>
      </Card>
    </section>
  );
}
