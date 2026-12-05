import { useState } from "react";
import { Link } from "react-router";
import { toast } from "sonner";

import { flatItems, useAdminDisputes, useMeMutation } from "@/api/me.hooks";
import {
  ADMIN_DISPUTE_STATUSES,
  DISPUTE_STATUSES,
  type Dispute,
  type DisputeStatus,
} from "@/api/me.schemas";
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
import { Label } from "@/components/ui/label";
import {
  NativeSelect,
  NativeSelectOption,
} from "@/components/ui/native-select";
import { Textarea } from "@/components/ui/textarea";
import { useFmt } from "@/features/platform/format";
import {
  EmptyState,
  LoadMore,
  QueryState,
} from "@/features/platform/query-state";
import { LIMITS } from "@/features/platform/schemas";
import { useT } from "@/i18n";
import { T } from "@/i18n/t";

function Row({ d }: { d: Dispute }) {
  const t = useT();
  const p = t.platform;
  const fmt = useFmt();
  type Settable = (typeof ADMIN_DISPUTE_STATUSES)[number];
  const settable = (ADMIN_DISPUTE_STATUSES as readonly string[]).includes(
    d.status,
  );
  const [status, setStatus] = useState<Settable>(
    settable ? (d.status as Settable) : "under_review",
  );
  const [note, setNote] = useState(d.resolution_note ?? "");
  const save = useMeMutation("setDisputeStatus");
  const sid = `dispute-status-${d.id}`;
  const nid = `dispute-note-${d.id}`;
  return (
    <Card>
      <CardHeader>
        <CardTitle className="flex flex-wrap items-center gap-2">
          <Link
            to={`/audit?order=${encodeURIComponent(d.order_id)}`}
            className="underline"
          >
            {d.order_id}
          </Link>
          <T>{p.disputes.reason[d.reason]}</T>
        </CardTitle>
        <CardAction>
          <Badge variant="secondary">
            <T>{p.disputes.status[d.status]}</T>
          </Badge>
        </CardAction>
      </CardHeader>
      <CardContent className="space-y-3 text-sm">
        <p className="text-muted-foreground">{fmt.day(d.created_at)}</p>
        <p className="whitespace-pre-wrap">{d.description}</p>
        <div className="space-y-1.5">
          <Label htmlFor={sid}>
            <T>{p.disputes.statusLabel}</T>
          </Label>
          <NativeSelect
            id={sid}
            value={status}
            onChange={(e) => setStatus(e.target.value as Settable)}
          >
            {ADMIN_DISPUTE_STATUSES.map((s) => (
              <NativeSelectOption key={s} value={s}>
                {p.disputes.status[s]}
              </NativeSelectOption>
            ))}
          </NativeSelect>
        </div>
        <div className="space-y-1.5">
          <Label htmlFor={nid}>
            <T>{p.admin.note}</T>
          </Label>
          <Textarea
            id={nid}
            maxLength={LIMITS.adminNote}
            value={note}
            onChange={(e) => setNote(e.target.value)}
          />
        </div>
        <Button
          size="sm"
          disabled={save.isPending}
          onClick={() =>
            save.mutate(
              { id: d.id, status, note: note.trim() },
              { onSuccess: () => toast.success(p.admin.statusChanged) },
            )
          }
        >
          <T>{p.admin.setStatus}</T>
        </Button>
      </CardContent>
    </Card>
  );
}

export function AdminDisputesPage() {
  const t = useT();
  const p = t.platform;
  const [status, setStatus] = useState<DisputeStatus | "">("open");
  const list = useAdminDisputes(status);
  return (
    <section aria-labelledby="admin-disputes-title" className="space-y-4">
      <PageHeader
        id="admin-disputes-title"
        title={p.admin.disputesTitle}
        lead={p.admin.disputesLead}
      />
      <div className="flex flex-wrap items-center gap-2">
        <Label htmlFor="dispute-filter">
          <T>{p.disputes.statusLabel}</T>
        </Label>
        <NativeSelect
          id="dispute-filter"
          value={status}
          onChange={(e) => setStatus(e.target.value as DisputeStatus | "")}
        >
          <NativeSelectOption value="">{p.common.all}</NativeSelectOption>
          {DISPUTE_STATUSES.map((s) => (
            <NativeSelectOption key={s} value={s}>
              {p.disputes.status[s]}
            </NativeSelectOption>
          ))}
        </NativeSelect>
        <Button asChild variant="outline" size="sm">
          <Link to="/review">
            <T>{p.admin.openConsole}</T>
          </Link>
        </Button>
      </div>
      <QueryState query={list}>
        {(data) => {
          const items = flatItems(data.pages);
          if (items.length === 0) return <EmptyState text={p.admin.empty} />;
          return (
            <>
              <ul className="space-y-3">
                {items.map((d) => (
                  <li key={`${d.id}-${d.status}`}>
                    <Row d={d} />
                  </li>
                ))}
              </ul>
              <LoadMore {...list} />
            </>
          );
        }}
      </QueryState>
    </section>
  );
}
