import { Link } from "react-router";

import { flatItems, useTickets } from "@/api/me.hooks";
import { PageHeader } from "@/components/page-header";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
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

export function SupportPage() {
  const t = useT();
  const s = t.platform.support;
  const fmt = useFmt();
  const tickets = useTickets();
  return (
    <section aria-labelledby="support-title" className="space-y-4">
      <PageHeader id="support-title" title={s.title} lead={s.lead} />
      <Button asChild>
        <Link to="/support/new">
          <T>{s.new}</T>
        </Link>
      </Button>
      <QueryState query={tickets}>
        {(data) => {
          const items = flatItems(data.pages);
          if (items.length === 0) return <EmptyState text={s.empty} />;
          return (
            <>
              <Table>
                <TableHeader>
                  <TableRow>
                    <TableHead>
                      <T>{s.subject}</T>
                    </TableHead>
                    <TableHead>
                      <T>{s.categoryLabel}</T>
                    </TableHead>
                    <TableHead>
                      <T>{t.platform.disputes.statusLabel}</T>
                    </TableHead>
                    <TableHead>
                      <T>{t.platform.disputes.created}</T>
                    </TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {items.map((x) => (
                    <TableRow key={x.id}>
                      <TableCell>
                        <Link
                          to={`/support/${encodeURIComponent(x.id)}`}
                          className="underline"
                        >
                          {x.subject}
                        </Link>
                      </TableCell>
                      <TableCell>
                        <T>{s.category[x.category]}</T>
                      </TableCell>
                      <TableCell>
                        <Badge variant="secondary">
                          <T>{s.status[x.status]}</T>
                        </Badge>
                      </TableCell>
                      <TableCell>{fmt.day(x.created_at)}</TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
              <LoadMore {...tickets} />
            </>
          );
        }}
      </QueryState>
    </section>
  );
}
