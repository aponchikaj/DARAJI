import { useState } from "react";
import { Link } from "react-router";

import { flatItems, useMyOrders } from "@/api/me.hooks";
import { ORDER_STATES, type OrderState } from "@/api/schemas";
import { PageHeader } from "@/components/page-header";
import { Badge } from "@/components/ui/badge";
import { Label } from "@/components/ui/label";
import {
  NativeSelect,
  NativeSelectOption,
} from "@/components/ui/native-select";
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

export function OrdersPage() {
  const t = useT();
  const o = t.platform.orders;
  const fmt = useFmt();
  const [state, setState] = useState<OrderState | "">("");
  const orders = useMyOrders(state);

  return (
    <section aria-labelledby="orders-title" className="space-y-4">
      <PageHeader id="orders-title" title={o.title} lead={o.lead} />
      <div className="flex items-center gap-2">
        <Label htmlFor="orders-state">
          <T>{o.filter}</T>
        </Label>
        <NativeSelect
          id="orders-state"
          value={state}
          onChange={(e) => setState(e.target.value as OrderState | "")}
        >
          <NativeSelectOption value="">
            {t.platform.common.all}
          </NativeSelectOption>
          {ORDER_STATES.map((s) => (
            <NativeSelectOption key={s} value={s}>
              {t.state[s]}
            </NativeSelectOption>
          ))}
        </NativeSelect>
      </div>
      <QueryState query={orders}>
        {(data) => {
          const items = flatItems(data.pages);
          if (items.length === 0) return <EmptyState text={o.empty} />;
          return (
            <>
              <Table>
                <TableHeader>
                  <TableRow>
                    <TableHead>#</TableHead>
                    <TableHead>
                      <T>{o.item}</T>
                    </TableHead>
                    <TableHead>
                      <T>{o.merchant}</T>
                    </TableHead>
                    <TableHead>
                      <T>{o.filter}</T>
                    </TableHead>
                    <TableHead>
                      <T>{o.total}</T>
                    </TableHead>
                    <TableHead>
                      <T>{o.created}</T>
                    </TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {items.map((order) => (
                    <TableRow key={order.order_id}>
                      <TableCell>
                        <Link
                          to={`/orders/${encodeURIComponent(order.order_id)}`}
                          className="underline"
                        >
                          {order.order_id}
                        </Link>
                      </TableCell>
                      <TableCell>
                        {order.checkout.items[0]?.name ?? "—"}
                      </TableCell>
                      <TableCell>{order.merchant_id}</TableCell>
                      <TableCell>
                        <Badge variant="secondary">
                          <T>{t.state[order.state]}</T>
                        </Badge>
                      </TableCell>
                      <TableCell>{fmt.gel(order.total)}</TableCell>
                      <TableCell>{fmt.day(order.created_at)}</TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
              <LoadMore {...orders} />
            </>
          );
        }}
      </QueryState>
    </section>
  );
}
