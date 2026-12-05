import { Link } from "react-router";

import { flatItems, useDisputes } from "@/api/me.hooks";
import { PageHeader } from "@/components/page-header";
import { Badge } from "@/components/ui/badge";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { useFmt } from "@/features/platform/format";
import {
  EmptyState,
  LoadMore,
  QueryState,
} from "@/features/platform/query-state";
import { useT } from "@/i18n";
import { T } from "@/i18n/t";

export function DisputesPage() {
  const t = useT();
  const d = t.platform.disputes;
  const fmt = useFmt();
  const disputes = useDisputes();
  return (
    <section aria-labelledby="disputes-title" className="space-y-4">
      <PageHeader id="disputes-title" title={d.title} lead={d.lead} />
      <QueryState query={disputes}>
        {(data) => {
          const items = flatItems(data.pages);
          if (items.length === 0) return <EmptyState text={d.empty} />;
          return (
            <>
              <Table>
                <TableHeader>
                  <TableRow>
                    <TableHead>
                      <T>{d.order}</T>
                    </TableHead>
                    <TableHead>
                      <T>{d.reasonLabel}</T>
                    </TableHead>
                    <TableHead>
                      <T>{d.statusLabel}</T>
                    </TableHead>
                    <TableHead>
                      <T>{d.created}</T>
                    </TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {items.map((x) => (
                    <TableRow key={x.id}>
                      <TableCell>
                        <Link
                          to={`/disputes/${encodeURIComponent(x.id)}`}
                          className="underline"
                        >
                          {x.order_id}
                        </Link>
                      </TableCell>
                      <TableCell>
                        <T>{d.reason[x.reason]}</T>
                      </TableCell>
                      <TableCell>
                        <Badge variant="secondary">
                          <T>{d.status[x.status]}</T>
                        </Badge>
                      </TableCell>
                      <TableCell>{fmt.day(x.created_at)}</TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
              <LoadMore {...disputes} />
            </>
          );
        }}
      </QueryState>
    </section>
  );
}
